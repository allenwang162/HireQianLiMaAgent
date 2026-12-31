"""Manual, read-only discovery and local application suppression."""
import hashlib
import json
from sqlalchemy import select
from backend import opportunities as db, discovery_graph, qualification as q
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import Literal
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, field_validator

from backend import job_sources as sources, market
from backend.database import now
from backend.fit import Fit, Priorities, resume_text

LEGACY_STARTERS = ["greenhouse:anthropic", "ashby:openai", "lever:palantir"]


class Options(BaseModel):
    market: bool = True
    auto: bool = False
    morning: bool = False
    targeted: bool = False
    preferences: Priorities | None = None
    hour: int = Field(default=8, ge=0, le=23)
    rubric: q.Rubric = Field(default_factory=q.Rubric)
    ai_session: str = Field(default="",max_length=80)
    boards: list[str] = Field(default_factory=list, max_length=500)
    links: list[str] = Field(default_factory=list, max_length=8)
    query: str = Field(default="", max_length=120, pattern=r"^[\w .+#,-]*$")
    history: str = Field(default="", max_length=50000)

    @field_validator("boards")
    @classmethod
    def validate_boards(cls, value):
        if any(not re.fullmatch(r"(greenhouse|ashby|lever):[a-zA-Z0-9_-]{1,80}", b) for b in value):
            raise ValueError
        return list(dict.fromkeys(value))

    @field_validator("links")
    @classmethod
    def validate_links(cls, links):
        if any(not sources.employer_page(url) for url in links):
            raise ValueError
        return list(dict.fromkeys(sources.employer_page(url)[1] for url in links))

    @field_validator("history")
    @classmethod
    def validate_history(cls, value):
        for parts in history_rows(value):
            if len(parts) != 4 or parts[0] not in ("linkedin", "gmail", "tracker") or not parts[1]:
                raise ValueError
            if parts[3] not in ("applied", "confirmed", "rejected"):
                raise ValueError
        return value


class Decision(BaseModel):
    key: str = Field(pattern="^[a-f0-9]{32}$")
    status: Literal["Applied", "Rejected", "Archived", "Restore", "In progress", "Recruiter screen", "Interview", "Offer", "Withdrawn"]


def history_rows(text):
    for line in text.casefold().splitlines():
        if line.strip():
            yield [p.strip() for p in line.split("|")]


def hidden(row, decisions, history):
    companies = {row["company"].casefold(), row["board"].split(":")[1].casefold()}
    ids = {v.casefold() for v in (row["req"], row["id"], row["title"])}
    return row["key"] in decisions or any(c in companies and i in ids for _, c, i, _ in history)


def identity(value):
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def carryovers(previous):
    rows = previous.get("jobs", []) + previous.get("review", [])
    if previous.get("ranking") != "fit-v2":
        rows += previous.get("prior", [])
    return rows


class Scanner:
    def __init__(self, store, resumes=None, models=None):
        self.progress = {}
        self.models = models
        self.resumes = resumes
        self.store = store
        self.lock = Lock()
        self.blocked = {}

    def options(self):
        saved = self.store.setting("scan_options")
        token = self.store.setting("board")
        if saved:
            if "rubric" not in saved and saved.get("market"):
                saved["boards"] = list(dict.fromkeys(saved.get("boards",[])+[b for _,b,_ in db.SEEDS if b.split(":")[0] in sources.HOSTS]))
            if "market" not in saved and saved["boards"] == LEGACY_STARTERS:
                saved["boards"] = []
            return Options(**saved)
        return Options(boards=["greenhouse:" + token] if token else [b for _,b,_ in db.SEEDS if not b.startswith("workday:")])

    def view(self):
        opts = self.options()
        history = list(history_rows(opts.history))
        decisions = self.store.setting("scan_decisions") or {}
        result = self.store.setting("latest_scan") or {}
        with self.store.engine.connect() as conn:
            blocked = set(conn.scalars(select(db.applications.c.job_id)))
        queue = []
        if result and result.get("ranking") != "fit-v2":
            result = dict(prior=carryovers(result),window=result.get("window", {}))
        if "window" not in result and not result.get("prior"):
            result = {}
        prior = [row for row in result.get("prior", []) if row["key"] not in blocked and not hidden(row, decisions, history)]
        for row in result.get("jobs", []):
            if row["key"] in blocked or hidden(row, decisions, history):
                continue
            queue.append(row)
        refresh_on_entry = bool(self.store.setting("board") and not self.store.setting("scan_options"))
        pending = self.store.setting("scan_pending")
        review = [r for r in result.get("review",[]) if r["key"] not in decisions]
        return dict(result, jobs=queue, prior=prior, review=review, pending=bool(pending), tracking=db.report(self.store), progress=self.progress, priorities=self.store.setting("ranking_preferences"), refresh_on_entry=refresh_on_entry, options=opts.model_dump(), search_ready=bool(os.getenv("BRAVE_SEARCH_API_KEY")),
                    excluded=result.get("suppressed", 0)+len(result.get("jobs", []))-len(queue), decisions=decisions,
                    history_sources=sorted({h[0] for h in history}))

    def decide(self, decision):
        with self.lock:
            decisions = self.store.setting("scan_decisions") or {}
            if decision.status == "Restore":
                with self.store.engine.connect() as conn:
                    if db.get(conn, db.applications, decision.key):
                        raise ValueError
                decisions.pop(decision.key, None)
            else:
                latest = self.store.setting("latest_scan") or {}
                row = next((r for r in latest.get("jobs", []) + latest.get("prior", []) + latest.get("review", [])
                            if r["key"] == decision.key), None)
                if not row:
                    row = decisions.get(decision.key)
                if not row:
                    raise ValueError
                if decisions.get(decision.key,{}).get("status") == "Rejected":
                    raise ValueError
                status = decisions.get(decision.key,{}).get("status")
                stages = ["In progress","Applied","Recruiter screen","Interview","Offer"]
                if status in ("Rejected","Withdrawn") or (status in stages and decision.status in stages
                        and stages.index(status)>stages.index(decision.status)):
                    raise ValueError
                decisions[decision.key] = dict(company=row["company"], title=row["title"], status=decision.status,
                                                updated=now())
                if decision.status != "Archived":
                    with self.store.engine.begin() as conn:
                        db.application(conn,decision.key,decision.status.upper().replace(" ","_"),
                                       decisions[decision.key],uuid4().hex)
            self.store.save_setting("scan_decisions", decisions)
            return self.view()

    def scan(self, opts, opening=False, scheduled=False):
        if not self.lock.acquire(blocking=False):
            raise BlockingIOError
        try:
            if opening:
                opts = self.options()
                previous = self.store.setting("latest_scan")
                legacy = self.store.setting("board") and not self.store.setting("scan_options")
                if legacy:
                    opts.auto = True
                if not opts.auto or opts.query or opts.targeted or (previous and previous.get("window") and time.time() - previous.get("ended", 0) < 60):
                    return self.view()
            self.scheduled = scheduled
            self.opts = opts.model_copy(update={"ai_session":"","query":"","targeted":False}) if scheduled else opts
            saved = opts.model_dump(exclude={"ai_session","preferences"})
            if opts.preferences and not scheduled and not opening:
                self.store.save_setting("ranking_preferences",opts.preferences.model_dump())
            if not scheduled:
                self.store.save_setting("scan_options", saved)
            self.prepare()
            context = [self.opts.model_dump(exclude={"preferences"}),self.fit.profile.model_dump(),self.fit.prefs.model_dump(),
                       self.fit.resume,self.records,self.store.setting("scan_decisions")]
            result = discovery_graph.execute(self,db.digest(json.dumps(context,sort_keys=True)))
            last = self.store.setting("latest_scan") or {}
            prior = last.get("jobs", []) + last.get("prior", []) if last.get("window") else []
            current = {r["key"] for r in result["jobs"]+result["review"]}
            result["prior"] = [dict(r, new=False) for r in prior if r["key"] not in current][:30]
            self.store.save_setting("scan:"+result["run"], {k:v for k,v in result.items() if k not in ("jobs", "prior", "window","review")})
            self.store.save_setting("latest_scan", result)
            seen = self.store.setting("scan_seen") or {}
            seen.update({row["key"]: row["first_seen"] for row in result["jobs"]})
            self.store.save_setting("scan_seen", seen)
            self.store.save_setting("scan_pending", None)
            discovery_graph.release(self.store,result["run"])
            self.progress = {"step":"summary","status":"complete"}
            return self.view()
        except Exception:
            self.progress = {"step":self.progress.get("step","scan"),"status":"error"}
            raise
        finally:
            self.lock.release()

    def prepare(self):
        self.records = self.store.records("fact")
        prefs = Priorities.model_validate(self.store.setting("ranking_preferences") or {})
        self.fit = Fit(self.store.get_profile(),prefs,self.records,resume_text(self.resumes))

    def load_profile(self, state):
        with self.store.engine.begin() as conn:
            db.put(conn,db.preferences,state["run"],dict(priorities=self.fit.prefs.model_dump(),
                   rubric=self.opts.rubric.model_dump(),boards=self.opts.boards),version="fit-v2")
        return dict(state, targets=self.fit.profile.target_roles)

    def reconcile(self, state):
        history = list(history_rows(self.opts.history))
        decisions = self.store.setting("scan_decisions") or {}
        ambiguous = []
        with self.store.engine.begin() as conn:
            for key,item in decisions.items():
                if item["status"] in ("Applied","Rejected") and not db.get(conn,db.applications,key):
                    db.application(conn,key,item["status"].upper(),item,db.digest("legacy"+key))
            for source,company,ref,status in history:
                db.put(conn,db.receipts,db.digest(json.dumps([source,company,ref,status])),
                       dict(company=company,ref=ref,status=status),source=source,status="imported" if ref else "ambiguous")
            for item in conn.scalars(select(db.receipts.c.payload)):
                if not item["ref"]:
                    ambiguous.append(item["company"])
                else:
                    history.append(("saved",item["company"],item["ref"],item["status"]))
        return dict(state, ambiguous=ambiguous, history=history)

    def query_list(self):
        prefs = self.fit.prefs
        roles = self.fit.profile.target_roles
        return list(dict.fromkeys(" ".join(filter(None,terms))[:120] for terms in [
            [*roles[:1],"remote",prefs.remote_country],
            [*roles[1:2],*prefs.technical[:3]],
            [*roles[2:3],"technical leadership",prefs.hybrid_city],
            [*prefs.industries[:2],*prefs.technical[-2:]],
            [*roles[-1:],"evaluation","developer productivity"]]))

    def queries(self, state):
        return dict(state, suggestions=self.query_list())

    def discover(self, graph):
        opts, started, fit = self.opts, graph["started"], self.fit
        boards = list(opts.boards)
        coverage, leads = {}, {}
        links = list(opts.links)
        key = os.getenv("BRAVE_SEARCH_API_KEY")
        for name, site in sources.SITES.items():
            if not key or not (opts.query.strip() or opts.targeted):
                coverage[name] = "Search disabled"
                continue
            try:
                terms = graph["suggestions"] if opts.targeted else [opts.query]
                term = terms[list(sources.SITES).index(name) % len(terms)]
                leads[name] = sources.search(key, site, term)
                coverage[name] = f"{len(leads[name])} search leads"
                for lead in leads[name]:
                    page = sources.employer_page(lead["url"])
                    if page and page[1] not in links:
                        links.append(page[1])
                    link = sources.board_from_link(lead["url"])
                    if link and link[0] not in boards:
                        boards.append(link[0])
            except (ValueError, KeyError, TypeError, httpx.HTTPError):
                coverage[name] = "Search unavailable"
                leads.pop(name, None)
            time.sleep(1.05)
        previous = self.store.setting("latest_scan") or {}
        state = previous.get("window", {})
        end = market.timestamp(started)
        cutoff = state.get("through", end - 7 * 86400)
        cursors = dict(state.get("failed", {}))
        snapshot = state.get("snapshot")
        index_refs = set()
        index_since = state.get("index_since", cutoff)
        next_index_since = index_since
        succeeded = False
        if opts.market:
            try:
                refs, version, count, missing = market.discover(fit, index_since, snapshot)
                index_refs.update(refs)
                if version != snapshot and not missing:
                    next_index_since = end
                snapshot = version
                coverage["Public index"] = (f"{count} leads · {len(refs)} sources" if count else
                                            "No new indexed leads")
                if missing:
                    coverage["Public index"] += f" · {missing} chunks unavailable"
                else:
                    succeeded = True
            except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
                coverage["Public index"] = "Index unavailable"
        return dict(graph,coverage=coverage,leads=leads,boards=boards,links=links,
                    snapshot=snapshot,index_refs=sorted(index_refs),index_since=index_since,
                    next_index_since=next_index_since,cutoff=cutoff,cursors=cursors,succeeded=succeeded,
                    old=state,rows=[],excluded=0,undated=0,attempted=0)

    def normalize(self, graph):
        configured = list(dict.fromkeys(graph["boards"] + graph["links"]))
        retry = graph["old"].get("retry", []) if self.opts.market else []
        previous = self.store.setting("latest_scan") or {}
        if self.scheduled:
            with self.store.engine.connect() as conn:
                for provider,token in conn.execute(select(db.sources.c.provider,db.sources.c.board)):
                    if provider in sources.HOSTS and self.opts.market:
                        configured.append(provider+":"+token)
        carry = [r["board"] if r["board"].split(":")[0] in sources.HOSTS else r["url"].removesuffix("/apply")
                 for r in carryovers(previous) if r.get("availability")!="CLOSED"]
        refs = list(dict.fromkeys(configured + graph["index_refs"] + retry + carry))
        if not refs and not self.opts.market:
            graph["coverage"]["Employer verification"] = "No employer sources available"
        return dict(graph,refs=refs,configured=configured,retry=[])

    def official(self, graph):
        fit,opts = self.fit,self.opts
        refs,configured = graph["refs"],graph["configured"]
        state,cutoff,cursors = graph["old"],graph["cutoff"],graph["cursors"]
        index_refs,index_since = graph["index_refs"],graph["index_since"]
        coverage,leads = graph["coverage"],graph["leads"]
        succeeded,end = graph["succeeded"],market.timestamp(graph["started"])
        decisions = self.store.setting("scan_decisions") or {}
        seen = self.store.setting("scan_seen") or {}
        previous = self.store.setting("latest_scan") or {}
        carry = {r["key"]:r for r in carryovers(previous)}
        old_ids = {(r["board"],r["id"]) for r in carry.values()}
        with self.store.engine.connect() as conn:
            applied = set(conn.scalars(select(db.applications.c.job_id)))
            known = {(r.url, r.job_id) for r in conn.execute(select(db.aliases.c.url,db.aliases.c.job_id))}
            known_reqs = dict(conn.execute(select(db.jobs.c.id,db.jobs.c.requisition)).all())
        by_url = {url:key for url,key in known}
        candidates = []
        excluded = undated = 0

        def lower_bound(ref):
            return cursors.get(ref, index_since if ref in index_refs and ref not in configured else cutoff)

        def load(ref):
            if self.blocked.get(ref, 0) > time.monotonic():
                return [], "Rate limited · try later"
            try:
                if ref.startswith("https://"):
                    rows, skipped = [sources.employer_listing(ref)], 0
                else:
                    rows, skipped = sources.listings(ref)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 429:
                    self.blocked[ref] = time.monotonic() + 300
                    return [], "Rate limited · try later"
                return [], "Board unavailable or incomplete"
            except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
                return [], "Board unavailable or incomplete"
            eligible = []
            unknown = 0
            since = lower_bound(ref)
            for row in rows:
                posted = market.timestamp(row.get("posted"))
                if posted is None:
                    unknown += 1
                elif (since < posted <= end or (not state and since == posted)
                      or (row["board"],row["id"]) in old_ids) and fit.evaluate(row):
                    eligible.append(row)
            return eligible, (len(rows), skipped, unknown)

        retry = []
        # Process bounded batches so large employer responses are released promptly.
        with ThreadPoolExecutor(max_workers=4) as pool:
            for offset in range(0, len(refs), 8):
                group = refs[offset:offset+8]
                for ref, (rows, summary) in zip(group, pool.map(load, group)):
                    if isinstance(summary, str):
                        coverage[ref] = summary
                        cursors.setdefault(ref, lower_bound(ref))
                        if ref not in configured:
                            retry.append(ref)
                        continue
                    succeeded = True
                    cursors.pop(ref, None)
                    total, skipped, unknown = summary
                    undated += unknown
                    coverage[ref] = f"{total} listings · {len(rows)} recent matches · {skipped} unsupported"
                    for row in rows:
                        row["sources"] = [row["board"]]
                        if ref in index_refs:
                            row["sources"].append("Public index")
                        for name, results in leads.items():
                            if any(sources.board_from_link(item["url"]) == (row["board"], row["id"])
                                   for item in results):
                                row["sources"].append(name)
                        company = row["company"].casefold()
                        row["key"] = identity(company + "|" + row["req"] if row["req"] else row["board"] + "|" + row["id"])
                        alias = by_url.get(row["url"])
                        if alias and (not row["req"] or not known_reqs.get(alias) or known_reqs[alias]==row["req"]):
                            row["key"] = alias
                        key = row["key"]
                        row["new"] = key not in carry and key not in seen
                        row["first_seen"] = seen.get(key,carry.get(key,{}).get("first_seen",graph["started"]))
                        row["last_seen"] = graph["started"]
                        row.update(availability="UNVERIFIED",reason="",entry=None)
                        exact = [status for _,company,ref,status in graph["history"] if ref and
                                 company in (row["company"].casefold(),row["board"].split(":")[1].casefold())
                                 and ref in (row["id"].casefold(),row["req"].casefold())]
                        if exact:
                            status = "REJECTED" if "rejected" in exact else "APPLIED"
                            with self.store.engine.begin() as conn:
                                db.application(conn,key,status,dict(title=row["title"],company=row["company"]),
                                               db.digest(status+key))
                            applied.add(key)
                        if key in applied or key in decisions or (state and key in seen and key not in carry):
                            excluded += 1
                            continue
                        if hidden(row,{},graph["history"]):
                            row["reason"] = "Possible prior application — resolve by requisition"
                        candidates.append(row)
        unique = {}
        for row in candidates:
            if row["key"] in unique:
                existing = unique[row["key"]]
                existing.setdefault("aliases",[]).append(row["url"])
                existing["sources"].extend(s for s in row["sources"] if s not in existing["sources"])
            else:
                unique[row["key"]] = row
        candidates = sorted(unique.values(),key=fit.order,reverse=True)
        candidates.sort(key=lambda r: not r["new"])
        seen_titles = {}
        for row in candidates:
            pair = (row["company"].casefold(),row["title"].casefold(),row["location"].casefold())
            other = seen_titles.get(pair)
            if other and (not row["req"] or not other["req"]):
                row["reason"] = other["reason"] = "Possible duplicate without confirmed requisition"
            seen_titles[pair] = row
        return dict(graph,rows=candidates[:90],eligible=len(candidates),excluded=excluded,undated=undated,
                    retry=retry,succeeded=succeeded,coverage=coverage,cursors=cursors)

    def qualify(self, graph):
        budget = 20
        for row in graph["rows"]:
            gate, reason = q.gate(row,self.fit)
            row["excluded"] = gate == "EXCLUDED"
            row["reason"] = reason or row["reason"]
            row["gaps"] = []
            if row["excluded"] or row["reason"]:
                continue
            if self.opts.ai_session:
                if not budget:
                    row["reason"] = "AI assessment limit reached"
                    continue
                budget -= 1
                try:
                    with self.models.lock:
                        if self.models.session != self.opts.ai_session:
                            raise ValueError
                        config = self.models.workflow.settings
                        if config.provider not in {"anthropic","openai","chatgpt"}:
                            raise ValueError
                    grade = q.consented_grade(self.store, config,row,self.records,self.fit.profile,graph["run"])
                    row["grade"] = grade
                    row["gaps"] = grade["gaps"]
                    if grade["gaps"] or grade["confidence"] == "low":
                        row["reason"] = "Mandatory evidence missing or confidence low"
                except Exception:
                    row["reason"] = "Assessment unavailable. Check approved evidence and model connection."
            elif not (row["_fit"][0][2] or row["_fit"][0][3]):
                row["reason"] = "No approved technical evidence. Review career facts."
            elif re.search(r"\b(required|requirements|minimum qualifications|must|prerequisites)\b",
                           row["description"],re.I):
                row["reason"] = "Review mandatory qualifications"
        return graph

    def verify(self, graph):
        def check(row):
            row["entry"] = "ENTRY"
            try:
                if sources.verify(row):
                    row["availability"] = "NEEDS_REVIEW" if row["reason"] else "VERIFIED_OPEN"
                else:
                    row["entry"] = None
            except (ValueError, TypeError, KeyError, AttributeError, httpx.HTTPError):
                row["entry"] = None
                row["availability"] = "UNVERIFIED"
            row["checked"] = now()
            return row

        checks = [r for r in graph["rows"] if not r["excluded"]]
        failures = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            for row in pool.map(check, checks):
                if row["availability"] in ("CLOSED","UNVERIFIED"):
                    board = row["board"]
                    failures[board] = failures.get(board,0)+1
        for board,count in failures.items():
            graph["coverage"][board+" · application pages"] = f"{count} closed or unverified"
        graph["attempted"] = len(checks)
        return graph

    def rank(self, graph):
        for row in graph["rows"]:
            self.fit.order(row)
            q.score(row,self.fit,self.opts.rubric,graph["started"])
            if row.get("grade"):
                row["why"] = row["grade"]["explanation"] + " · " + row["why"]
        graph["rows"].sort(key=lambda r:(not r["new"],-r["score"],r["key"]))
        return graph

    def persist(self, graph):
        with self.store.engine.begin() as conn:
            for row in graph["rows"]:
                if row.get("excluded"):
                    row.update(availability="NEEDS_REVIEW",bucket="Excluded")
                db.persist(conn,graph["run"],row)
        return graph

    def summary(self, graph):
        state = graph["old"]
        if graph["succeeded"]:
            state = dict(through=market.timestamp(graph["started"]),failed=graph["cursors"],
                         snapshot=graph["snapshot"], retry=graph["retry"], index_since=graph["next_index_since"])
        def public(row):
            return {k:v for k,v in row.items() if not k.startswith("_") and k not in ("description","grade")}
        ready = [public(r) for r in graph["rows"] if r["bucket"] in ("Strong","Reasonable")]
        review = [public(r) for r in graph["rows"] if r["bucket"]=="Review"]
        report = dict(ranking="fit-v2",run=graph["run"],started=graph["started"],ended=time.time(),
                      checked=now(),coverage=graph["coverage"],jobs=ready[:20],review=review,window=state,
                      initial=not graph["old"],since=graph["cutoff"],candidates=graph.get("eligible",0),
                      attempted=graph["attempted"],verified=sum(r["availability"]=="VERIFIED_OPEN" for r in graph["rows"]),
                      undated=graph["undated"],suppressed=graph["excluded"],source_count=len(graph["refs"]),scheduled=self.scheduled,
                      archived=sum(r["bucket"]=="Archive" for r in graph["rows"]),
                      ambiguous=len(graph["ambiguous"]),suggestions=graph["suggestions"])
        with self.store.engine.begin() as conn:
            db.put(conn,db.runs,report["run"],report,started=report["started"],status="complete",finished=report["checked"])
        return dict(graph,report=report)
