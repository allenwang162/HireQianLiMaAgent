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
HUMAN = {"LOGIN_REQUIRED", "CAPTCHA_REQUIRED"}
MESSAGES = {
    "HOST_UNAVAILABLE": "The employer’s application hostname could not be resolved. Check the official Apply link and retry when it is reachable. No file was sent.",
    "ACCESS_BLOCKED": "The employer browser could not establish access. Check the page before continuing.",
    "RESOLUTION_ERROR": "Unable to check the posting. Check access or use the direct employer link.",
    "LOGIN_REQUIRED": "Sign in using the dedicated browser, then select Resume.",
    "CAPTCHA_REQUIRED": "Complete verification yourself in the dedicated browser, then select Resume.",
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
        self.browser = JobBrowser(self.store.private_dir)
        self.lock = asyncio.Lock()
        self.waiting_field = None
        self.current = None
        self.event = None
        self.graph = self.manager = None

    async def close(self):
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
            message=MESSAGES.get(status, ""),
            resumable=status in HUMAN,
            key=f.get("key"),
            step=f["step"],
            trace=f["trace"],
            ats=f.get("ats"),
            review=review,
        )

    def trace(self, url, title, observed, start):
        f = self.current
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
                    and observed not in {"REVIEW_READY", "UNKNOWN_QUESTION"}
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
        graph.add_edge(START, STEPS[0])
        for step in (*STEPS, "WAIT_OWNER"):
            graph.add_conditional_edges(step, lambda data: data["route"])
        self.graph = graph.compile(checkpointer=saver)

    async def run_step(self, data, step):
        f = self.current
        assert data["thread"] == f["thread"]
        f["step"] = step
        f["error"] = None
        route = END
        started = time.monotonic()
        try:
            route = await self.perform(step)
        except Stop as exc:
            f["status"] = f["error"] = exc.status
            if not f["trace"] or f["trace"][-1]["observed"] != exc.status:
                self.trace(
                    f.get("ats_url") or f["canonical_url"], "", exc.status, started
                )
            if exc.status in {"HOST_UNAVAILABLE", "ACCESS_BLOCKED"} and not f.get(
                "transfer_started"
            ):
                route = "WAIT_OWNER"
                f["resume"] = "OPEN_APPLICATION"
            if exc.status in HUMAN:
                route = "WAIT_OWNER"
                f["resume"] = step
        except Exception:
            f["status"] = f["error"] = (
                "CHECK_TRANSFER" if f.get("transfer_started") else "RESOLUTION_ERROR"
            )
            self.trace(f.get("ats_url") or f["canonical_url"], "", f["status"], started)
        self.save()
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
            self.save()
            job = await self.resolve()
            if (
                job["url"] != f["posting"]["url"]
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
                from backend.workday import review_fields

                await review_fields(self)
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
        await self.build()
        self.current, self.event = f, event
        config = {"configurable": {"thread_id": f["thread"]}}
        try:
            with tracing_context(enabled=False):
                await self.graph.ainvoke(
                    {"thread": f["thread"]} if new else Command(resume=True), config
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

    async def start(self, url):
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
            return await self.invoke(f, new=True)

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
            label = q["label"]
            page = self.browser.pages.get(thread)
            try:
                workday.approved(self.state, f)
                await workday.confirm_identity(page, f)
                if reply.action == "checked":
                    handle = self.waiting_field[1]
                    box = page.get_by_label(label, exact=True)
                    if (await box.count() != 1 or not await box.is_visible() or
                            not await box.evaluate("(e,h)=>e===h && !!e.value.trim() && e.validity.valid", handle)):
                        raise HTTPException(409, "I couldn't verify that edit. Check the field or skip it.")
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
            self.waiting_field = None
            f["review"].pop("question")
            f.setdefault("handled", []).append(label)
            return await self.invoke(f)

    async def resume(self, thread):
        async with self.lock:
            f = self.read(thread)
            if not f or f["status"] not in HUMAN:
                raise HTTPException(409, "This step is no longer waiting for sign-in.")
            if f.get("version"):
                # After an interruption, recheck the exact approved document and page.
                from backend.workday import approved

                try:
                    approved(self.state, f)
                except Stop:
                    raise HTTPException(
                        409, "Review the current posting and resume before continuing."
                    ) from None
            return await self.invoke(
                f,
                event=dict(
                    version=f.get("version"),
                    visual=f.get("visual", False),
                    authorized=bool(f.get("version")),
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
            if f["status"] not in {
                "AWAITING_APPROVAL",
                "HOST_UNAVAILABLE",
                "ACCESS_BLOCKED",
            } or f.get("transfer_started"):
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
                f, event=dict(version=version, authorized=True, visual=visual)
            )
