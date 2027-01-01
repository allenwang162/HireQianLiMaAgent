"""URL-002. SQLite business state and durable LangGraph owner interrupts.

Only workflow identifiers enter checkpoints. Page content and provider data never
enter the graph channels. Model calls remain in the existing consented preview.
"""

import asyncio
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from sqlalchemy import select

from backend import opportunities as db
from playwright.async_api import TimeoutError as BrowserTimeout
from backend.database import now
from backend.job_url import normalize
from backend.job_browser import JobBrowser, Stop, verify

STEPS = (
    "NORMALIZE_URL",
    "RESOLVE_JOB",
    "VERIFY_IDENTITY",
    "FETCH_DESCRIPTION",
    "CHECK_HISTORY",
    "MATCH_EVIDENCE",
    "TAILOR_RESUME",
    "VALIDATE_PDF",
    "OPEN_APPLICATION",
    "CLASSIFY_FORM",
    "AUTOFILL",
    "REVIEW_READY",
)
HUMAN = {"LOGIN_REQUIRED", "CAPTCHA_REQUIRED", "FORM_HELP", "FIELD_HELP"}
MESSAGES = {
    "FORM_HELP": "I found the posting but couldn’t recognize the next application screen. Open the same job’s Autofill with Resume step. Leave the upload to me.",
    "FIELD_HELP": "Please review the remaining fields in the employer tab. Fill in what you know and leave submission for final review.",
    "EMPLOYER_UNVERIFIED": "The posting loaded, but I couldn’t verify the employer. Review the page or provide the posting details.",
    "HOST_UNAVAILABLE": "The employer’s application hostname could not be resolved. Check the official Apply link and retry when it is reachable. No file was sent.",
    "ACCESS_BLOCKED": "The employer browser could not establish access. Check the page before continuing.",
    "RESOLUTION_ERROR": "Unable to check the posting. Check access or use the direct employer link.",
    "LOGIN_REQUIRED": "Sign in using the dedicated browser, then select Continue.",
    "CAPTCHA_REQUIRED": "Complete verification yourself in the dedicated browser, then select Continue.",
    "CLOSED": "The posting is closed. Choose another job.",
    "ALREADY_APPLIED": "This job is already in your application history.",
    "IDENTITY_MISMATCH": "I couldn’t confirm the same employer, title and requisition. Check the direct employer link.",
    "TIMEOUT": "The posting did not finish loading after two attempts. Check the browser or paste the direct employer link.",
    "BROWSER_UNAVAILABLE": "The private browser could not open. Close other workspace sessions and try again.",
    "CHECK_TRANSFER": "Check the open form and attachment before continuing. No automatic retry.",
    "UNKNOWN_QUESTION": "Review the remaining questions in the browser. Nothing was submitted.",
    "REVIEW_READY": "Review the filled fields in the browser. Nothing was submitted.",
    "UNSUPPORTED": "Open this application manually. No verified autofill adapter is available.",
}


def trace_url(url):
    u = urlsplit(url)
    if re.fullmatch(r"/jobs/view/\d+/", u.path):
        return "https://" + u.hostname + u.path
    return "https://" + (u.hostname or "unknown") + "/[redacted]"


class JobFlow:
    def __init__(self, state):
        self.state, self.store = state, state.career
        from backend.agent_browser import AgentBrowser
        self.browser = JobBrowser(self.store.private_dir)
        self.activity = getattr(state, "activity", None)
        self.browser.activity = self.activity
        self.handoff = AgentBrowser(self)
        self.lock = asyncio.Lock()
        self.waiting_field = None
        self.current = None
        self.event = None
        self.graph = self.manager = None

    async def close(self):
        await self.handoff.close()
        await self.browser.close()
        if self.manager:
            await self.manager.__aexit__(None, None, None)

    def save(self):
        f = self.current
        with self.store.engine.begin() as conn:
            db.put(conn, db.workflows, f["thread"], f, job_id=f.get("key", ""))

    def read(self, thread):
        with self.store.engine.connect() as conn:
            return db.get(conn, db.workflows, thread)

    def output(self, f):
        status = f["status"]
        review = f.get("review")
        if review and review.get("question") and (
            not self.waiting_field or self.waiting_field[0] != review["question"]["token"]
        ):
            review = dict(review, question=None, remaining=["The original field is unavailable. Review the form manually."])
        return dict(
            thread=f["thread"],
            status=status,
            canonical_url=f["canonical_url"],
            browser_job=({k: f["posting"].get(k) for k in ("company","title","req")}
                         if f.get("ats") == "workday" and f.get("version") else None),
            message=f.get("handoff_hint") or MESSAGES.get(status, ""),
            resumable=status in HUMAN,
            ai_available=status == "EMPLOYER_UNVERIFIED" and f.get("ai_available", False),
            key=f.get("key"),
            step=f["step"],
            trace=f["trace"],
            route_shape=f.get("route_shape"),
            ats=f.get("ats"),
            recover_tab=bool(status == "FIELD_HELP" and f.get("ats") == "workday"
                             and f.get("transfer_started") and not self.browser.pages.get(f["thread"])),
            review=review,
        )

    def trace(self, url, title, observed, start):
        f = self.current
        if self.activity:
            self.activity.record("browser", f["step"], observed, f["thread"], start,
                                 "warning" if observed in MESSAGES else "info")
        # Never copy arbitrary document titles, queries, form values or errors to logs.
        safe_title = "[redacted]" if title else ""
        if title and observed == "POSTING":
            safe_title = "[job page " + db.digest(title)[:10] + "]"
        f["trace"] = (
            f["trace"]
            + [
                dict(
                    url=trace_url(url),
                    title=safe_title,
                    observed=observed,
                    wait="visible job + Apply, login, challenge, closed or form",
                    duration_ms=round(1000 * (time.monotonic() - start)),
                    step=f["step"],
                    error=observed
                    if observed in MESSAGES
                    and observed not in {"REVIEW_READY", "UNKNOWN_QUESTION", "STEP_CHANGED"}
                    else None,
                )
            ]
        )[-40:]
        self.save()

    async def build(self):
        if self.graph:
            return
        if self.store.backend != "sqlite":
            raise HTTPException(
                409, "Persistent resolution requires the local SQLite workspace."
            )
        self.manager = AsyncSqliteSaver.from_conn_string(
            str(self.store.private_dir / "job-checkpoints.sqlite3")
        )
        saver = await self.manager.__aenter__()
        graph = StateGraph(dict)
        for step in STEPS:

            async def run(data, name=step):
                return await self.run_step(data, name)

            graph.add_node(step, run)

        def pause(data):
            interrupt(data["status"])
            return dict(data, route=data["resume"])

        graph.add_node("WAIT_OWNER", pause)
        # Reconciliation can enter review only, never the file selection node.
        graph.add_conditional_edges(START, lambda data: "REVIEW_READY" if data.get("reconciled")
                                    else "OPEN_APPLICATION"
                                    if data.get("retry_form") else STEPS[0])
        for step in (*STEPS, "WAIT_OWNER"):
            graph.add_conditional_edges(step, lambda data: data["route"])
        self.graph = graph.compile(checkpointer=saver)

    async def run_step(self, data, step):
        f = self.current
        assert data["thread"] == f["thread"]
        f.pop("handoff_hint", None)
        f["step"] = step
        f["error"] = None
        route = END
        started = time.monotonic()
        try:
            route = await self.perform(step)
        except Stop as exc:
            f["status"] = f["error"] = exc.status
            if exc.status == "IDENTITY_MISMATCH":
                from backend.workday import IdentityStop
                if isinstance(exc, IdentityStop):
                    f["handoff_hint"] = "I paused because I couldn’t verify the " + exc.check + " in Workday."
            if not f["trace"] or f["trace"][-1]["observed"] != exc.status:
                self.trace(
                    f.get("ats_url") or f["canonical_url"], "", exc.status, started
                )
            if exc.status in {"HOST_UNAVAILABLE", "ACCESS_BLOCKED"} and not f.get(
                "transfer_started"
            ):
                route = "WAIT_OWNER"
                f["resume"] = "OPEN_APPLICATION"
            if exc.status == "LOGIN_REQUIRED" and f.get("ats") == "workday":
                from backend.workday import PROFILE_GATE, PROFILE_HINT
                page = self.browser.pages.get(f["thread"])
                try:
                    if page and not page.is_closed() and await page.evaluate(PROFILE_GATE):
                        f["handoff_hint"] = PROFILE_HINT
                except Exception:
                    pass  # Keep the login pause if the document changed.
            if exc.status == "FORM_HELP":
                from backend.workday import handoff_hint
                try:
                    f["handoff_hint"] = await handoff_hint(self.browser.pages.get(f["thread"]))
                except Exception:
                    pass
            if exc.status in HUMAN:
                route = "WAIT_OWNER"
                f["resume"] = step
        except Exception:
            f["status"] = f["error"] = (
                "CHECK_TRANSFER" if f.get("transfer_started") else "RESOLUTION_ERROR"
            )
            self.trace(f.get("ats_url") or f["canonical_url"], "", f["status"], started)
        self.save()
        if self.activity:
            self.activity.record("agent", step, f.get("error") or ("paused" if route == "WAIT_OWNER" else "completed"),
                                 f["thread"], started, "warning" if route == "WAIT_OWNER" else
                                 "error" if f.get("error") else "info")
        return dict(
            thread=f["thread"], route=route, status=f["status"], resume=f.get("resume")
        )

    async def resolve(self):
        f = self.current
        for attempt in range(2):
            try:
                async with asyncio.timeout(60):
                    return await self.browser.resolve(f, self.trace)
            except (Stop, TimeoutError) as exc:
                if isinstance(exc, Stop) and exc.status != "TIMEOUT":
                    raise
                if attempt:
                    raise Stop("TIMEOUT") from None
            except (ValueError, HTTPException):
                raise Stop("IDENTITY_MISMATCH") from None

    async def perform(self, step):
        from backend.apply import history

        f = self.current
        if step == "NORMALIZE_URL":
            f["canonical_url"] = normalize(f["original_url"])
        elif step == "RESOLVE_JOB":
            f["posting"] = await self.resolve()
        elif step == "VERIFY_IDENTITY":
            job = f["posting"]
            verify(f["identity"], job, job["url"])
            f.update(
                ats_url=job.get("application_link", job["url"]),
                ats=job["ats"],
                requisition=job["req"],
            )
        elif step == "FETCH_DESCRIPTION":
            if len(f["posting"]["description"].strip()) < 30:
                raise Stop("IDENTITY_MISMATCH")
            f["description_hash"] = db.digest(f["posting"]["description"])
        elif step == "CHECK_HISTORY":
            job = f["posting"]
            with self.store.engine.begin() as conn:
                if history(conn, job) or history(
                    conn, dict(job, url=f["canonical_url"])
                ):
                    raise Stop("ALREADY_APPLIED")
                existing = next(
                    (
                        j
                        for j in conn.scalars(select(db.imports.c.payload))
                        if j.get("verified")
                        and j.get("thread")
                        and j["url"] == job["url"]
                        and j.get("req") == job.get("req")
                        and j.get("pay") == job.get("pay")
                        and j["description"] == job["description"]
                        and j["company"] == job["company"]
                        and j["title"] == job["title"]
                    ),
                    None,
                )
                if existing:
                    job = existing
                    previous = (
                        db.get(conn, db.workflows, job["thread"])
                        if job.get("thread")
                        else None
                    )
                    if previous:
                        f.update(
                            key=job["key"],
                            existing_thread=previous["thread"],
                            status=previous["status"],
                        )
                        return END
                else:
                    job.update(
                        created=now(),
                        key=uuid4().hex,
                        thread=f["thread"],
                        canonical_url=f["canonical_url"],
                    )
                    db.put(conn, db.imports, job["key"], job, created=job["created"])
                f.update(key=job["key"], status="RESOLVED", resume="MATCH_EVIDENCE")
            return "WAIT_OWNER"
        elif step == "MATCH_EVIDENCE":
            from backend.tailoring import plan

            draft = plan(self.state, f["posting"])
            f["evidence"] = [
                r["record_id"] for r in draft["facts"] if r["status"] == "approved"
            ]
            f["match"] = draft["overlap"]
        elif step == "TAILOR_RESUME":
            try:
                self.event["result"] = await asyncio.to_thread(self.event["build"])
            except HTTPException as error:
                self.event["error"] = error
            if "error" in self.event or not (
                self.event["result"].get("preview")
                or self.event["result"].get("original")
            ):
                f.update(status="RESOLVED", resume="MATCH_EVIDENCE")
                return "WAIT_OWNER"
        elif step == "VALIDATE_PDF":
            result = self.event["result"]
            file = result.get("preview") or result["original"]
            if result.get("preview") and not (
                1 <= file["pages"] <= 2 and file["rewritten"]
            ):
                raise Stop("IDENTITY_MISMATCH")
            f.update(
                pdf_hash=file["checksum"],
                selection=getattr(result.get("layout"), "selection", None),
                status="AWAITING_APPROVAL",
                resume="OPEN_APPLICATION",
            )
            return "WAIT_OWNER"
        elif step == "OPEN_APPLICATION":
            if not self.event or not self.event.get("authorized"):
                raise Stop("CHECK_TRANSFER")
            f.update(
                visual=self.event.get("visual", False),
                version=self.event["version"],
                resume_path="/api/apply/files/" + self.event["version"] + ".pdf",
            )
            if f["ats"] == "workday":
                from backend.workday import approved
                from backend.workday_control import save_pdf
                save_pdf(self.store.private_dir, f, approved(self.state, f)[0])
            self.save()
            f.pop("application_binding", None)
            expected = dict(f["identity"])
            job = await self.resolve()
            if (
                any(job.get(k) != f["posting"].get(k) for k in ("company", "title", "req"))
                or f["identity"] != expected
                or job["url"] != f["posting"]["url"]
                or job.get("application_link", job["url"]) != f["ats_url"]
                or db.digest(job["description"]) != f["description_hash"]
                or job.get("pay") != f["posting"].get("pay")
            ):
                raise Stop("IDENTITY_MISMATCH")
            with self.store.engine.connect() as conn:
                if history(conn, job) or history(
                    conn, dict(job, url=f["canonical_url"])
                ):
                    raise Stop("ALREADY_APPLIED")
        elif step == "CLASSIFY_FORM":
            if f["ats"] == "icims":
                from backend.computer_use import open_form
            elif f["ats"] == "workday":
                from backend.workday import open_form
            else:
                raise Stop("UNSUPPORTED")

            for attempt in range(2):
                try:
                    await open_form(self)
                    break
                except (BrowserTimeout, TimeoutError):
                    if f["ats"] == "workday" and not f.get("transfer_started"):
                        # A human may already be interacting with this page. Do not navigate away.
                        raise Stop("FORM_HELP") from None
                    if attempt:
                        raise Stop("TIMEOUT") from None
                    # Recover only before file selection, from a fresh verified page.
                    job = await self.resolve()
                    if (
                        job["url"] != f["posting"]["url"]
                        or job.get("application_link", job["url"]) != f["ats_url"]
                        or db.digest(job["description"]) != f["description_hash"]
                        or job.get("pay") != f["posting"].get("pay")
                    ):
                        raise Stop("IDENTITY_MISMATCH")
        elif step == "AUTOFILL":
            if f["ats"] == "icims":
                from backend.computer_use import fill_form
            else:
                from backend.workday import fill_form

            started = time.monotonic()
            f["review"] = await fill_form(self)
            self.trace(f["ats_url"], "", "FIELDS_CHECKED", started)
        elif step == "REVIEW_READY":
            if f["ats"] == "workday":
                from backend.workday_steps import advance

                await advance(self)
                if f["review"]["remaining"] and not f["review"].get("question"):
                    raise Stop("FIELD_HELP")
                if f["review"].get("question"):
                    f.update(status="UNKNOWN_QUESTION", resume="REVIEW_READY")
                    self.trace(f["ats_url"], "", f["status"], time.monotonic())
                    return "WAIT_OWNER"
            f["status"] = (
                "UNKNOWN_QUESTION" if f["review"]["remaining"] else "REVIEW_READY"
            )
            self.trace(f["ats_url"], "", f["status"], time.monotonic())
            return END
        return STEPS[STEPS.index(step) + 1]

    async def invoke(self, f, *, new=False, event=None):
        self.browser.resume_control(f["thread"])
        await self.build()
        self.current, self.event = f, event
        config = {"configurable": {"thread_id": f["thread"]}}
        try:
            with tracing_context(enabled=False):
                await self.graph.ainvoke(
                    {"thread": f["thread"], "retry_form": bool(event and event.get("retry_form")),
                     "reconciled": bool(event and event.get("reconciled"))}
                    if new else Command(resume=True), config
                )
        finally:
            self.current = self.event = None
        if f.get("existing_thread"):
            existing = self.read(f["existing_thread"])
            if existing["status"] == "AWAITING_APPROVAL":
                return self.output(dict(existing, status="RESOLVED"))
            return self.output(existing)
        self.store.save_setting(
            "resolution:pending", f["thread"] if f["status"] in HUMAN or
            (f["status"] == "UNKNOWN_QUESTION" and f["review"].get("question")) else None
        )
        return self.output(f)

    async def start(self, url, interpret_session=None):
        canonical = normalize(url)
        async with self.lock:
            with self.store.engine.connect() as conn:
                for row in conn.scalars(select(db.workflows.c.payload)):
                    if (
                        row["canonical_url"] == canonical
                        and row["status"] in HUMAN
                        and not row.get("existing_thread")
                    ):
                        return self.output(row)
            f = dict(
                original_url=url,
                canonical_url=canonical,
                thread=uuid4().hex,
                step="NORMALIZE_URL",
                status="RESOLVING",
                trace=[],
            )
            from backend.agent_browser import interpret_employer
            if interpret_session:
                self.browser.interpret = lambda data: interpret_employer(self.state, interpret_session, data)
            try:
                return await self.invoke(f, new=True)
            finally:
                if interpret_session:
                    self.browser.interpret = None

    async def answer(self, thread, reply):
        from backend import workday

        async with self.lock:
            f = self.read(thread)
            q = (f or {}).get("review", {}).get("question")
            if (not q or f["status"] != "UNKNOWN_QUESTION" or
                    self.store.setting("resolution:pending") != thread or
                    q["token"] != reply.token or not self.waiting_field or
                    self.waiting_field[0] != reply.token):
                raise HTTPException(409, "This question expired. Review the employer tab manually.")
            self.browser.resume_control(thread)
            label = q["label"]
            page = self.browser.pages.get(thread)
            try:
                workday.approved(self.state, f)
                await workday.confirm_identity(page, f)
                remembered = False
                if q.get("items"):
                    from backend.workday_questions import answer
                    await answer(self, page, f, reply)
                elif reply.action in {"checked", "remember_edit"}:
                    value = await workday.manual_answer(page, f, label, *self.waiting_field[1:])
                    if reply.action == "remember_edit" and value is not None:
                        value = workday.checked_answer(label, value)
                        workday.remember_answer(self.store, f["posting"], label, value)
                        remembered = True
                    f["review"]["fields"].append(label)
                elif reply.action != "skip":
                    value = workday.checked_answer(label, reply.answer)
                    await workday.enter_answer(page, f, label, self.waiting_field[1], value)
                    if reply.action == "remember":
                        workday.remember_answer(self.store, f["posting"], label, value)
            except HTTPException:
                raise
            except Exception:
                raise HTTPException(409, "Check the field in the employer tab. I could not verify it.") from None
            watch = self.waiting_field[2]
            self.waiting_field = None
            try:
                await watch.evaluate("watch=>watch.stop()")
                await watch.dispose()
            except Exception:
                # Navigation already disposed the field's execution context.
                pass
            f["review"].pop("question")
            if not q.get("items"):
                f.setdefault("handled", []).append(label)
            result = await self.invoke(f)
            if reply.action in {"checked", "remember_edit"}:
                result["edit_remembered"] = remembered
            return result

    async def check_saved(self, thread, *, upload_empty=False, open_login=False):
        from backend import workday
        from backend.workday_control import recover, saved_attachment
        from backend.workday_tabs import select_application
        from playwright.async_api import Error

        async with self.lock:
            f = self.read(thread)
            if (not f or f.get("ats") != "workday" or f.get("status") != "CHECK_TRANSFER"
                    or f.get("step") != "REVIEW_READY" or not f.get("transfer_started")
                    or self.store.setting("resolution:pending") not in (None, "", thread)):
                raise HTTPException(409, "Reopen the approved job before checking its attachment.")
            try:
                pdf, _ = workday.approved(self.state, f)
                b = self.browser
                b.resume_control(thread)
                page = b.pages.get(thread)
                if not page or page.is_closed():
                    page = await b.acquire(thread, f["ats_url"])
                    if page.url != f["ats_url"]:
                        await page.goto(f["ats_url"], wait_until="domcontentloaded", timeout=b.timeout)
                    await page.wait_for_function(workday.VISIBLE, timeout=b.timeout)
                    if open_login:
                        from backend.workday_control import open_sign_in
                        state = await open_sign_in(b, page, f)
                        b.give_control(thread, page, f["ats_url"])
                        return {"check": state}
                    state = await recover(b, page, f)
                    page = b.pages[thread]
                    if state not in {"FORM", "ATTACHED", "CHECK_FILE"}:
                        if state not in {"CLOSED","PRIOR","ALREADY_APPLIED"}:
                            if state in {"LOGIN_REQUIRED", "CHOICES", "HOME_LOGIN", "DRAFT_FOUND", "CAPTCHA_REQUIRED"}:
                                b.give_control(thread, page, f["ats_url"])
                            else:
                                b.human.add(page)
                        return {"check": state}
                if open_login:
                    from backend.workday_control import open_sign_in
                    state = await open_sign_in(b, page, f)
                    b.give_control(thread, page, f["ats_url"])
                    return {"check": state}
                await page.bring_to_front()
                selection = await select_application(b, f)
                if selection != "TAB_SAME":
                    b.human.add(page)
                    if selection == "TAB_RECHECK" and "/apply" in urlsplit(page.url).path:
                        if await page.evaluate(workday.FORM) == "LOGIN_REQUIRED":
                            return {"check": "LOGIN_REQUIRED"}
                        try:
                            await workday.confirm_identity(page, f)
                        except workday.IdentityStop:
                            return {"check": "JOB_UNVERIFIED"}
                        return {"check": "STEP_UNCLEAR"}
                    return {"check": selection}
                await workday.confirm_identity(page, f)
                before = page.url
                from backend.workday_control import inspect_draft, upload_experience
                state, area = await inspect_draft(page)
                # A denied write cannot prevent read-only inspection or authorize replay.
                if thread in b.write_blocks:
                    if area is not None and await saved_attachment(page, pdf, area) == "MATCH":
                        return {"check": "MATCH_PAUSED"}
                    return {"check": "BLOCKED"}
                if state == "EMPTY_EXPERIENCE":
                    if f.get("experience_attempt"):
                        return {"check": "UNCERTAIN"}
                    if not upload_empty:
                        return {"check": "EMPTY_EXPERIENCE"}
                    result = await upload_experience(self, f, page, area, pdf)
                elif state == "INSPECT":
                    result = await saved_attachment(page, pdf, area)
                    if area is not None and result == "UNSEEN":
                        result = "OCCUPIED"
                else:
                    result = state
                if result != "MATCH":
                    b.human.add(page)
                    return {"check": result}
                await workday.confirm_identity(page, f)
                if page.url != before or await select_application(b, f) != "TAB_SAME":
                    return {"check": "CHECK"}
                workday.approved(self.state, f)
                f["review"].pop("retry_empty", None)
                f["review"].pop("attachment_pending", None)
                f["review"]["attachment_verified"] = True
                return await self.invoke(f, new=True, event={"reconciled": True})
            except (Error, Stop, ValueError):
                raise HTTPException(409, "I couldn’t verify the saved attachment. No automatic retry.") from None

    async def resume(self, thread, choice=None, *, retry_empty=False):
        async with self.lock:
            f = self.read(thread)
            if not f or f["status"] not in HUMAN or self.store.setting("resolution:pending") != thread:
                raise HTTPException(409, "This browser step is no longer active.")
            self.browser.resume_control(thread)
            if retry_empty and (choice or f.get("ats") != "workday" or f["status"] != "FIELD_HELP"
                    or not f.get("transfer_started") or f.get("retry_used") or f.get("resume") != "REVIEW_READY"):
                raise HTTPException(409, "This upload retry is unavailable.")
            if self.activity:
                self.activity.record("agent", "continue", "received", thread)
            if f["status"] == "LOGIN_REQUIRED" and f.get("ats") == "workday" and f.get("version"):
                self.browser.end_registration(self.browser.pages.get(thread))
            if f.get("transfer_started") and f.get("resume") != "REVIEW_READY":
                raise HTTPException(409, "Check the attachment manually. No repeat upload.")
            if f["status"] == "FIELD_HELP":
                page = self.browser.pages.get(thread)
                if not page or page.is_closed():
                    raise HTTPException(409, "The original tab is unavailable. Review the existing draft manually.")
            if f.get("version"):
                # After an interruption, recheck the exact approved document and page.
                from backend.workday import approved

                try:
                    approved(self.state, f)
                except Stop:
                    raise HTTPException(
                        409, "Review the current posting and resume before continuing."
                    ) from None
            if f.get("version") and f.get("ats") == "workday":
                from backend.workday_tabs import select_application
                code = await select_application(self.browser, f, choice)
                if retry_empty and code != "TAB_SAME":
                    raise HTTPException(409, "Open the single verified upload tab before retrying.")
                if code in {"TAB_MULTIPLE", "TAB_PINNED"}:
                    return dict(self.output(f), tab_help=code,
                                tabs=[dict(id=token, number=self.browser.context.pages.index(page)+1)
                                      for token,page in self.browser.tab_choices.get(thread, {}).items()
                                      if page in self.browser.context.pages])
            return await self.invoke(
                f,
                event=dict(
                    version=f.get("version"),
                    visual=f.get("visual", False),
                    authorized=bool(f.get("version")), retry_empty=retry_empty,
                ),
            )

    async def preview(self, job, build):
        async with self.lock:
            f = self.read(job["thread"])
            if f["status"] == "AWAITING_APPROVAL":
                result = await asyncio.to_thread(build)
                file = result.get("preview") or result.get("original")
                if file:
                    f.update(
                        pdf_hash=file["checksum"],
                        selection=getattr(result.get("layout"), "selection", None),
                    )
                    with self.store.engine.begin() as conn:
                        db.put(conn, db.workflows, f["thread"], f, job_id=job["key"])
                return result
            if f["status"] != "RESOLVED":
                raise HTTPException(409, "Check the current workflow before tailoring.")
            event = {"build": build}
            await self.invoke(f, event=event)
            if "error" in event:
                raise event["error"]
            if "result" not in event:
                raise HTTPException(
                    409, "Recheck the job and active resume before tailoring."
                )
            return event["result"]

    async def prepare(self, job, version, visual=False):
        async with self.lock:
            f = self.read(job["thread"])
            retry_form = (f.get("status") in {"TIMEOUT", "IDENTITY_MISMATCH"} and f.get("step") == "CLASSIFY_FORM"
                          and f.get("ats") == "workday" and f.get("version") == version)
            if (not retry_form and f["status"] not in {
                "AWAITING_APPROVAL",
                "HOST_UNAVAILABLE",
                "ACCESS_BLOCKED",
            }) or f.get("transfer_started"):
                raise HTTPException(
                    409, "Check the current application before retrying."
                )
            with self.store.engine.connect() as conn:
                for prior in conn.scalars(select(db.workflows.c.payload)):
                    if prior.get("ats_url") == f["ats_url"] and prior.get(
                        "transfer_started"
                    ):
                        raise HTTPException(
                            409, "Check the existing attachment. No second upload."
                        )
            return await self.invoke(
                f, new=retry_form, event=dict(version=version, authorized=True, visual=visual, retry_form=retry_form)
            )
