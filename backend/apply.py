"""Phase 3. Link intake and private, append-only resume versions."""
from base64 import b64decode, b64encode
from hashlib import sha256
import re
import asyncio
from backend.job_url import normalize as clean_url, classify
from uuid import uuid4
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response, Form, UploadFile
from backend.resume_store import MAX_BYTES, ResumeStore
from pydantic import Field, StrictInt, StrictBool
from sqlalchemy import insert, select

from backend import job_sources as sources, opportunities as db
from backend.database import now
from backend.queue_scan import identity
from backend.resume_export import PageLimit, balanced_rows, focused_rows, render
from backend.schemas import Input, Text
from backend.rewriting import Turn, VERSION, propose
from backend.resume_pipeline import EXPORT_WORDING, edit_signature, review_draft, tailor
from backend.tailoring import automatic_layout, plan

router = APIRouter(prefix="/api/apply")


class Posting(Input):
    interpret_session: str | None = Field(default=None, max_length=128)
    url: str = Field(max_length=4096)
    browser: StrictBool = False
    company: str = Field(default="", max_length=150)
    title: str = Field(default="", max_length=180)
    req: str = Field(default="", max_length=100)
    location: str = Field(default="", max_length=200)
    pay: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=30000)


class Selection(Input):
    repair: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    formatting_only: StrictBool = False
    tailor: StrictBool = False
    automatic: StrictBool = False
    skip: StrictBool = False
    session: str | None = None


class OriginalApproval(Input):
    base: str
    checksum: str
    approved: StrictBool


class Layout(Input):
    selection: str
    highlights: list[StrictInt] = Field(max_length=6)
    emphasis: list[StrictInt] = Field(default_factory=list, max_length=3)
    header: StrictInt


class ReviewRequest(Layout):
    session: str = Field(min_length=1, max_length=128)
    preview_hash: str


class Rewrite(Layout):
    message: Text
    turns: list[Turn] = Field(default_factory=list, max_length=4)
    share: StrictBool
    session: str = Field(min_length=1, max_length=128)
    preview_hash: str


class Export(Layout):
    reviewed_changes: StrictBool = False
    approved: StrictBool
    preview_hash: str | None = None


def read_posting(value):
    url = clean_url(value.url)
    if value.description:
        if not value.company or not value.title or len(value.description) < 30:
            raise HTTPException(422, "Add employer, role and at least 30 characters of job description.")
        return dict(value.model_dump(), url=url, verified=False, id="", board="")
    board = sources.board_from_link(url)
    try:
        if board:
            rows, _ = sources.listings(board[0])
            row = next(r for r in rows if r["id"] == board[1])
        elif sources.employer_page(url):
            row = sources.employer_listing(url)
        else:
            return None
        if row["description"] and sources.verify(row):
            return dict(row, verified=True)
    except Exception:
        pass
    return None


def history(conn, job):
    company = job["company"].casefold()
    req = (job["req"] or "").casefold()
    refs = {v.casefold() for v in (job["id"], job["req"]) if v}
    keys = set(conn.scalars(select(db.aliases.c.job_id).where(db.aliases.c.url == job["url"])))
    if req:
        keys.add(identity(company + "|" + job["req"]))
    if job["board"]:
        keys.add(identity(job["board"] + "|" + job["id"]))
    if req:
        tracked = select(db.jobs.c.id, db.jobs.c.payload).where(
            db.jobs.c.employer_id == db.digest(company))
        for key, row in conn.execute(tracked):
            if (row.get("requisition_id") or "").casefold() == req:
                keys.add(key)
    status = conn.scalar(select(db.applications.c.status).where(db.applications.c.job_id.in_(keys)))
    if status:
        return status
    for r in conn.scalars(select(db.receipts.c.payload)):
        if r["company"].casefold() == company and (r["ref"] or "").casefold() in refs:
            return r["status"]
    return None


def load(conn, key):
    job = db.get(conn, db.imports, key)
    if not job:
        raise HTTPException(404, "Job not found.")
    return dict(job, history=history(conn, job))


@router.get("")
def workspace(request: Request):
    with request.app.state.career.engine.connect() as conn:
        # A committed version is the readiness record. Never insert a submission
        # into the application tracker merely because the owner saved a resume.
        latest = {}
        for key, version in conn.execute(select(db.versions.c.job_id, db.versions.c.payload)
                                         .order_by(db.versions.c.created.desc())):
            latest.setdefault(key, version)
        result = []
        for key, job in conn.execute(select(db.imports.c.id, db.imports.c.payload)
                                     .order_by(db.imports.c.created.desc())):
            tracked = history(conn, job)
            version = latest.get(key)
            workflow = (db.get(conn, db.workflows, job["thread"]) or {}
                        if job.get("ats") == "workday" and job.get("thread") else {})
            result.append(dict(key=key, company=job["company"], title=job["title"],
                               transfer_review=bool(workflow.get("transfer_started") and not tracked),
                               check_saved=bool(workflow.get("status") == "CHECK_TRANSFER"
                                                and workflow.get("step") == "REVIEW_READY"),
                               created=job["created"], tracked=tracked,
                               manual_control=bool(version and request.app.state.preparations.manual.get(key) == version["id"]),
                               form_open=bool(version and request.app.state.preparations.views.get(key, (None,))[0] == version["id"]),
                               prepare_version=(version["id"] if version and not tracked and job["verified"]
                                                and (job["board"].startswith(("ashby:", "greenhouse:")) or job.get("ats") in {"workday","icims"})
                                                and "pdf" in version["checksums"] else None),
                               original=bool(version and version.get("template") in ("original","uploaded")),
                               status=tracked or ("Ready to apply" if version else "Tailor resume")))
        return result


@router.get("/{key}/history")
def job_history(key: str, request: Request):
    with request.app.state.career.engine.connect() as conn:
        job = load(conn, key)
        versions = list(conn.scalars(select(db.versions.c.payload).where(db.versions.c.job_id == key)
                                     .order_by(db.versions.c.created.desc())))
    return dict(job=job, versions=versions)


@router.post("")
async def add(value: Posting, request: Request):
    url = clean_url(value.url)
    if not value.description and (value.browser or classify(url) in {"linkedin", "workday"}):
        return await request.app.state.job_flow.start(value.url, value.interpret_session)
    job = await asyncio.to_thread(read_posting, value)
    if not job:
        return {"manual": True}
    job.update(created=now(), key=uuid4().hex, canonical_url=url)
    with request.app.state.career.engine.begin() as conn:
        for prior in conn.scalars(select(db.imports.c.payload).order_by(db.imports.c.created.desc())):
            if all(job[k] == prior[k] for k in ("company","title","req","url","description","pay","location","verified")):
                return {"key": prior["key"]}
        conn.execute(insert(db.imports).values(id=job["key"], created=job["created"], payload=job))
    return {"key": job["key"]}


class PostingView(Input):
    url: str = Field(max_length=4096)
    thread: str = Field(default="", max_length=64)


@router.post("/posting-view")
async def posting_view(value: PostingView, request: Request):
    from backend.agent_browser import posting_frame
    return await posting_frame(request.app.state.job_flow, value.url, value.thread)


class BrowserControl(Input):
    action: Literal["open", "frame", "take", "resume"]
    version: Text
    token: str = Field(default="", max_length=64)


@router.post("/resolution/{thread}/browser")
async def agent_browser(thread: str, value: BrowserControl, request: Request):
    return await request.app.state.job_flow.handoff.control(thread, value)


class AttachmentCheck(Input):
    open_login: StrictBool = False
    upload_empty: StrictBool = False


@router.post("/resolution/{thread}/check-saved")
async def check_saved(thread: str, request: Request, value: AttachmentCheck):
    return await request.app.state.job_flow.check_saved(thread, upload_empty=value.upload_empty, open_login=value.open_login)


@router.post("/resolution/{thread}/focus")
async def focus_browser(thread: str, request: Request):
    flow = request.app.state.job_flow
    async with flow.lock:
        f = flow.read(thread)
        page = flow.browser.pages.get(thread)
        if (f and f.get("ats") == "workday" and f["status"] == "FIELD_HELP"
                and f.get("transfer_started") and not page
                and flow.store.setting("resolution:pending") == thread):
            from backend import workday
            from backend.job_browser import Stop
            from backend.workday_control import save_pdf, recover
            from playwright.async_api import Error as BrowserError
            try:
                pdf, _ = workday.approved(flow.state, f)
                save_pdf(flow.store.private_dir, f, pdf)
                page = await flow.browser.acquire(thread, f["ats_url"])
                if page.url != f["ats_url"]:
                    await page.goto(f["ats_url"], wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_function(workday.VISIBLE, timeout=12000)
                state = await recover(flow.browser, page, f)
                page = flow.browser.pages[thread]
            except (Stop, TimeoutError, OSError, BrowserError):
                raise HTTPException(409, "Could not recover the verified posting. No upload attempted.") from None
            flow.browser.give_control(thread, page, f["ats_url"])
            return {"focused": True, "recovered": state}
        if (f and f.get("ats") == "workday" and f["status"] == "REVIEW_READY"
                and page and not page.is_closed()):
            from backend.workday import confirm_identity
            from backend.workday_steps import STEP
            if (await page.evaluate(STEP))["step"] != "Review":
                raise HTTPException(409, "Check the current Workday step in the browser.")
            await confirm_identity(page, f)
            await page.bring_to_front()
            request.app.state.activity.record("agent", "takeover", "started", thread)
            return {"focused": True}
        if (not f or flow.store.setting("resolution:pending") != thread or not page
                or page.is_closed() or f["status"] not in {"LOGIN_REQUIRED", "CAPTCHA_REQUIRED", "UNKNOWN_QUESTION", "FORM_HELP", "FIELD_HELP"}):
            raise HTTPException(409, "The tab is unavailable. Use Continue to recheck access.")
        if f["status"] == "FORM_HELP":
            from urllib.parse import urlsplit
            if urlsplit(page.url)[:2] != urlsplit(f["ats_url"])[:2]:
                raise HTTPException(409, "Return to the verified employer tab first.")
            flow.browser.human.add(page)
        if f.get("ats") == "workday" and f.get("version"):
            if not flow.browser.give_control(thread, page, f["ats_url"]):
                raise HTTPException(409, "Return to the verified Workday tab first.")
        await page.bring_to_front()
        watching = False
        if f["status"] == "LOGIN_REQUIRED" and f.get("ats") == "workday" and f.get("version"):
            watching = await flow.browser.owner_login(page, f["ats_url"])
        request.app.state.activity.record("agent", "takeover", "started", thread)
        result = {"focused": True, "watching": watching}
        if f["status"] == "FIELD_HELP" and f.get("ats") == "workday":
            result["watching"] = True
        if watching:
            from backend.job_url import public_url
            posting = public_url(f["ats_url"])
            if re.fullmatch(r"/(?:[a-z]{2}-[A-Z]{2}/)?[\w-]+/job/[^/]+/[^/]+/?", posting.path):
                result["posting"] = posting._replace(query="", fragment="").geturl()
        return result


@router.post("/resolution/{thread}/login-status")
async def login_status(thread: str, request: Request):
    flow = request.app.state.job_flow
    page = flow.browser.pages.get(thread)
    pending = flow.store.setting("resolution:pending") == thread
    if pending and page and flow.read(thread).get("status") == "FIELD_HELP":
        blocked = flow.browser.write_blocks.get(thread)
        return {"active": True, "signal": "write_blocked" if blocked else ""}
    active = pending and page in flow.browser.registration
    return {"active": active, "signal": await flow.browser.login_signal(page) if active else ""}


class FieldReply(Input):
    token: Text
    action: Literal["skip", "once", "remember", "checked", "remember_edit"]
    answer: str = Field(default="", max_length=500)


@router.post("/resolution/{thread}/answer")
async def resolution_answer(thread: str, reply: FieldReply, request: Request):
    result = await request.app.state.job_flow.answer(thread, reply)
    request.app.state.activity.record("agent", "answer", reply.action, thread)
    return result


class ResumeChoice(Input):
    retry_empty: StrictBool = False
    choice: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")


@router.post("/resolution/{thread}/resume")
async def resume_resolution(thread: str, request: Request, reply: ResumeChoice | None = None):
    return await request.app.state.job_flow.resume(thread, reply.choice if reply else None, retry_empty=bool(reply and reply.retry_empty))


@router.get("/resolution/{thread}")
def resolution(thread: str, request: Request):
    flow = request.app.state.job_flow
    row = flow.read(thread)
    if not row:
        raise HTTPException(404, "Workflow not found.")
    return flow.output(row)


@router.post("/{key}/preview")
async def preview(key: str, value: Selection, request: Request):
    state = request.app.state
    with state.career.engine.connect() as conn:
        job = load(conn, key)
    if job.get("thread") and (value.tailor or value.skip):
        return await state.job_flow.preview(job, lambda: build_preview(key, value, request))
    return await asyncio.to_thread(build_preview, key, value, request)


def build_preview(key: str, value: Selection, request: Request):
    state = request.app.state
    result = job_history(key, request)
    job = result["job"]
    versions = result["versions"]
    if job["history"] or not state.resume_store.active():
        return result
    if value.skip:
        base, content = original_file(state.resume_store)
        return dict(result, original=dict(base=base["id"], format=base["format"],
                    checksum=sha256(content).hexdigest(), file=b64encode(content).decode("ascii")))
    try:
        if value.tailor and (not value.session or not value.automatic or not job["description"].strip()):
            raise HTTPException(409, "Connect a model and provide the job description for this job.")
        draft = plan(state, job, None if value.tailor else value.session)
    except HTTPException as exc:
        if value.session:
            raise
        return dict(result, error=exc.detail)
    selection = db.digest(str((key, draft["fingerprint"], draft["model"], draft["chosen"])))
    with state.career.engine.begin() as conn:
        if not db.get(conn, db.selections, selection):
            conn.execute(insert(db.selections).values(id=selection, job_id=key,
                         payload=dict(key=key, fingerprint=draft["fingerprint"], model=draft["model"],
                                      chosen=draft["chosen"])))
    if versions and not value.session and not value.formatting_only:
        previous = versions[0]
        if previous.get("fingerprint") == draft["fingerprint"]:
            selection = previous["selection"]
            draft.update(chosen=previous["highlights"], saved_header=previous["header"],
                         saved_emphasis=previous["emphasis"])
    if value.automatic:
        with state.career.engine.connect() as conn:
            suggestion = db.get(conn, db.selections, selection)
        layout = Layout(selection=selection, **automatic_layout(draft))
        changes = []
        if value.tailor:
            # v9 incorporates approved evidence in context, never prepend raw facts.
            layout.highlights = []
            with state.career.engine.connect() as conn:
                prior_edits = {edit_signature(item["edits"]) for item in conn.scalars(
                    select(db.selections.c.payload).where(db.selections.c.job_id != key))
                    if item.get("edits") and item.get("fingerprint") == draft["fingerprint"]}

            result = tailor(state, value.session, job, draft, layout, prior_edits, repair=value.repair)
            changes = result["matches"]
            suggestion = dict(suggestion, parent=selection, header=layout.header, **result)
            layout.selection = uuid4().hex
        while True:
            try:
                files, pages = render_draft(layout, draft, suggestion, job)
                if value.tailor:
                    if state.models.session != value.session or plan(state, job)["fingerprint"] != draft["fingerprint"]:
                        raise HTTPException(409, "The source changed. Reopen this job.")
                    with state.career.engine.begin() as conn:
                        if history(conn, job):
                            raise HTTPException(409, "Application status changed. Reopen the job.")
                        conn.execute(insert(db.selections).values(id=layout.selection, job_id=key, payload=suggestion))
                return dict(job=job, layout=layout, changes=changes, audit=suggestion.get("audit"), preview=preview_payload(files, pages, suggestion))
            except Overflow:
                # Only reduce optional additions on a new draft, never saved content.
                if not layout.highlights or "saved_header" in draft:
                    return dict(job=job, error=Overflow().detail)
                layout.highlights.pop()
            except HTTPException as exc:
                return dict(job=job, error=exc.detail)
    return dict(result, draft=draft, selection=selection)


def original_file(store):
    base = store.active()
    path = store.active_document()
    if not base or not path or path.parent.name != base["id"]:
        raise HTTPException(409, "Reopen this job with your current resume.")
    return base, path.read_bytes()


@router.post("/{key}/upload")
def approve_upload(key: str, request: Request, file: UploadFile, approved: bool = Form(False)):
    if not approved:
        raise HTTPException(409, "Review the file before saving.")
    try:
        content = file.file.read(MAX_BYTES + 1)
        _, suffix = ResumeStore.validate_file(file.filename or "", content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    finally:
        file.file.close()
    ext = suffix[1:]
    version = dict(id=uuid4().hex, created=now(), job=key, template="uploaded",
                   model="Original", checksums={ext: sha256(content).hexdigest()})
    with request.app.state.career.engine.begin() as conn:
        if load(conn, key)["history"]:
            raise HTTPException(409, "Application already tracked.")
        archive(conn, key, version, {ext: content})
    return version


@router.post("/{key}/original")
def approve_original(key: str, value: OriginalApproval, request: Request):
    state = request.app.state
    base, content = original_file(state.resume_store)
    checksum = sha256(content).hexdigest()
    if not value.approved or value.base != base["id"] or value.checksum != checksum:
        raise HTTPException(409, "Review your current original resume before saving.")
    ext = base["format"]
    version = dict(id=uuid4().hex, created=now(), base=value.base, job=key,
                   model="Original", template="original", checksums={ext: checksum})
    with state.career.engine.begin() as conn:
        if load(conn, key)["history"] or state.resume_store.active() != base:
            raise HTTPException(409, "Resume or application history changed. Reopen this job.")
        archive(conn, key, version, {ext: content})
    return version


def prepare(key: str, value: Layout, state):
    with state.career.engine.connect() as conn:
        job = load(conn, key)
        suggestion = db.get(conn, db.selections, value.selection)
    if job["history"] or not suggestion or suggestion["key"] != key:
        raise HTTPException(409, "Check application history and approve a current preview first.")
    draft = plan(state, job)
    if draft["fingerprint"] != suggestion["fingerprint"]:
        raise HTTPException(409, "Evidence changed. Reopen the job and review again.")
    ids = value.highlights
    lines = [line for line, _ in draft["lines"]]
    if (not 1 <= value.header <= min(6, len(lines)) or len(ids) != len(set(ids))
            or any(i < value.header or i not in draft["emphasis"] for i in value.emphasis)
            or any(i < 0 or i >= len(draft["facts"]) for i in ids)):
        raise HTTPException(422, "Select valid evidence and header lines.")
    facts = [draft["facts"][i] for i in ids]
    files, pages = render_draft(value, draft, suggestion, job)
    return files, pages, draft, facts, suggestion, job


class Overflow(HTTPException):
    def __init__(self):
        super().__init__(422, "This draft exceeds two pages. Shorten the base resume or use your original resume.")


def expertise_headline(job, body):
    # Only surface specialties present in both the reviewed source and posting.
    areas = ("Enterprise Architecture", "Solution Architecture", "Software Engineering",
             "Cloud Architecture", "Platform Engineering", "Distributed Systems",
             "Machine Learning", "Artificial Intelligence", "Data Engineering",
             "Cybersecurity", "Azure", "AWS", "Python", "Java", "SQL", "Project Management")
    shared = [name for name in areas if all(re.search(r"\b"+re.escape(name)+r"\b", text, re.I)
              for text in (body, job["description"]+" "+job["title"]))
              and name.casefold()!=job["company"].casefold()]
    return " | ".join(shared[:3]) or "Professional Expertise"


def render_draft(value, draft, suggestion, job):
    lines = [line for line, _ in draft["lines"]]
    ids = value.highlights
    facts = [draft["facts"][i] for i in ids]
    edits = suggestion.get("edits", {})
    if edits and suggestion["header"] != value.header:
        raise HTTPException(409, "Undo the rewrite before changing the contact header.")
    for i in range(value.header, len(lines)):
        lines[i] = edits.get(f"b{i}", lines[i])
    focus = suggestion.get("focus")
    contact = lines[:value.header]
    indices = list(range(value.header, len(lines)))
    if focus:
        if (len(contact) == 3 and "|" in contact[1] and "@" in contact[2]
                and not re.search(r"@|https?://|www\.|linkedin|github|\d{3}", contact[1], re.I)
                and re.search(r"\b(engineer|architect|lead|manager|director|developer|consultant|analyst|specialist|designer|scientist)\b",
                              contact[1], re.I)):
            contact = [contact[0], contact[2]]
        if focus["candidates"]:
            start = indices.index(int(focus["candidates"][0][1:]))
            indices[start:start+len(focus["candidates"])] = [int(k[1:]) for k in focus["selected"]]
        for group in focus.get("roles", []):
            ordered = [int(k[1:]) for k in group]
            start = indices.index(min(ordered))
            if sorted(ordered) != indices[start:start + len(ordered)]:
                raise HTTPException(422, "Career history changed. Rebuild the draft.")
            indices[start:start + len(ordered)] = ordered
    title = edits.get("title", job["title"])
    if job.get("thread"):
        source = " ".join(line for line, _ in draft["lines"][value.header:])
        title = expertise_headline(job, source)
        content = " ".join(lines + [edits.get(f"h{i}", f["payload"]["text"]) for i,f in zip(ids,facts)])
        if EXPORT_WORDING.search(content):
            raise HTTPException(422,"Remove application wording or total years of experience before export.")
    try:
        body, emphasis = [], []
        split = balanced_rows(edits, focus.get("ranges", [])) if focus else {}
        for i in indices:
            parts = split.get(f"b{i}", [lines[i]])
            if focus and focus.get("template") == "noto-v7" and f"b{i}" in edits:
                parts = focused_rows(lines[i])
            if i in value.emphasis:
                emphasis.extend(range(len(body), len(body) + len(parts)))
            body.extend(parts)
        files, pages = render(contact, title,
                              [edits.get(f"h{i}", f["payload"]["text"]) for i, f in zip(ids, facts)], body,
                              emphasis, job["description"],
                              ordered_skills=bool(focus and focus["selected"]), planned=bool(focus and "roles" in focus),
                              reconstructed=bool(focus and focus.get("template") in {"noto-v5", "noto-v6", "noto-v7", "noto-v8"}),
                              expanded=bool(focus and focus.get("template") in {"noto-v6", "noto-v7", "noto-v8"}),
                              focused=bool(focus and focus.get("template") in {"noto-v7", "noto-v8"}))
    except PageLimit:
        raise Overflow()
    except Exception:
        raise HTTPException(422, "Export failed text validation. Check for unsupported symbols or long lines.")
    return files, pages


def preview_payload(files, pages, suggestion):
    return dict(pdf=b64encode(files["pdf"]).decode("ascii"), pages=pages,
                rewritten=bool(suggestion.get("edits")), parent=suggestion.get("parent"),
                checksum=sha256(files["pdf"]).hexdigest())


@router.post("/{key}/pdf")
def pdf_preview(key: str, value: Layout, request: Request):
    files, pages, _, _, suggestion, _ = prepare(key, value, request.app.state)
    return preview_payload(files, pages, suggestion)


@router.post("/{key}/review")
def review_preview(key: str, value: ReviewRequest, request: Request):
    state = request.app.state
    files, _, draft, _, selection, job = prepare(key, value, state)
    if not selection.get("edits") or sha256(files["pdf"]).hexdigest() != value.preview_hash:
        raise HTTPException(409, "Review the latest tailored PDF first.")
    report = review_draft(state, value.session, job, draft, value, selection)
    if plan(state, job)["fingerprint"] != draft["fingerprint"]:
        raise HTTPException(409, "Evidence changed. Reopen the job.")
    return report


@router.post("/{key}/rewrite")
def rewrite(key: str, value: Rewrite, request: Request):
    state = request.app.state
    files, _, draft, _, parent, job = prepare(key, value, state)
    if sha256(files["pdf"]).hexdigest() != value.preview_hash:
        raise HTTPException(409, "The preview changed. Review the latest draft first.")
    reply, edits, changes, model = propose(state, value, job, draft, parent)
    if not changes:
        return dict(reply=reply, changes=[])
    selection = uuid4().hex
    child = dict(parent, parent=value.selection, edits=edits, header=value.header,
                 prompt="title-cleanup-v1" if model == "local" else VERSION, model=model)
    if plan(state, job)["fingerprint"] != draft["fingerprint"]:
        raise HTTPException(409, "Evidence changed. Reopen the job.")
    # Render before persisting so an invalid or oversized edit cannot replace a usable draft.
    files, pages = render_draft(value, draft, child, job)
    with state.career.engine.begin() as conn:
        if history(conn, job):
            raise HTTPException(409, "Application history changed. Reopen the job.")
        conn.execute(insert(db.selections).values(id=selection, job_id=key, payload=child))
    return dict(reply=reply, changes=changes, selection=selection, **preview_payload(files, pages, child))


@router.post("/{key}/export")
def export(key: str, value: Export, request: Request):
    if not value.approved:
        raise HTTPException(409, "Review the resume before saving.")
    state = request.app.state
    files, pages, draft, facts, suggestion, job = prepare(key, value, state)
    if suggestion.get("edits") and (not value.reviewed_changes or not value.preview_hash):
        raise HTTPException(409, "Review the rewritten claims for accuracy before saving.")
    if value.preview_hash is not None and value.preview_hash != sha256(files["pdf"]).hexdigest():
        raise HTTPException(409, "The PDF changed. Reopen the job to review it again.")
    version = dict(id=uuid4().hex, created=now(), base=draft["base"], job=key, header=value.header, emphasis=value.emphasis,
                   fingerprint=draft["fingerprint"], highlights=value.highlights,
                   evidence=list(dict.fromkeys([(f["record_id"], f["revision"]) for f in facts] +
                                               [tuple(ref) for ref in suggestion.get("fact_refs", {}).values()])),
                   selection=value.selection,
                   model=suggestion["model"], template=(suggestion.get("focus") or {}).get("template", "noto-v4.1"),
                   layout_style="carlito-v1" if (suggestion.get("focus") or {}).get("template") in {"noto-v7","noto-v8"} else "legacy",
                   prompt=suggestion.get("prompt", "selector-v1"),
                   pages=pages, validation="owner reviewed and text checked",
                   checksums={k: sha256(v).hexdigest() for k,v in files.items()})
    if plan(state, job)["fingerprint"] != draft["fingerprint"]:
        raise HTTPException(409, "Evidence changed. Review again.")
    with state.career.engine.begin() as conn:
        if history(conn, job):
            raise HTTPException(409, "Application history changed. Reopen the job.")
        archive(conn, key, version, files)
    return version


def archive(conn, key, version, files):
    job = db.get(conn, db.imports, key)
    if job.get("thread"):
        flow = db.get(conn, db.workflows, job["thread"])
        flow.update(saved_version=version["id"], artifacts={
            ext: "/api/apply/files/"+version["id"]+"."+ext for ext in files})
        db.put(conn, db.workflows, job["thread"], flow, job_id=key)
    conn.execute(insert(db.versions).values(id=version["id"], job_id=key,
                 created=version["created"], payload=version))
    for ext, data in files.items():
        conn.execute(insert(db.artifacts).values(id=version["id"]+"."+ext, job_id=key,
                     payload=b64encode(data).decode("ascii")))


@router.get("/files/{version}.{ext}")
def download(version: str, ext: str, request: Request):
    with request.app.state.career.engine.connect() as conn:
        meta = db.get(conn, db.versions, version)
        if not meta or ext not in meta["checksums"] or ext not in ("pdf", "docx"):
            raise HTTPException(404, "Unknown resume version.")
        data = b64decode(db.get(conn, db.artifacts, version+"."+ext) or "")
    if sha256(data).hexdigest() != meta["checksums"][ext]:
        raise HTTPException(409, "Archive integrity check failed.")
    mime = "application/pdf" if ext == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="resume-{version}.{ext}"'})


@router.post("/{key}/matches-link")
def matches_link(key: str, value: Posting, request: Request):
    with request.app.state.career.engine.connect() as conn:
        job = load(conn, key)
    url = clean_url(value.url)
    identity = sources.board_from_link(url)
    if job.get("thread"):
        return {"matches": bool(job["verified"] and url in {job["url"], job["canonical_url"]})}
    return {"matches": bool(job["verified"] and identity and identity == (job["board"], job["id"]))}


class FormVersion(Input):
    version: str = Field(pattern=r"^[a-f0-9]{32}$")


@router.post("/{key}/form-view")
async def form_view(key: str, value: FormVersion, request: Request):
    return await request.app.state.preparations.frame(key, value.version)


class FieldEdit(FormVersion):
    model_config = {"str_strip_whitespace": False}
    token: str = Field(pattern=r"^[a-f0-9]{32}$")
    previous: str = Field(max_length=5000)
    value: str = Field(max_length=5000)


@router.post("/{key}/edit-field")
async def edit_field(key: str, value: FieldEdit, request: Request):
    return await request.app.state.preparations.edit(
        key, value.version, value.token, value.previous, value.value)


class AnswerField(FormVersion):
    field: str = Field(min_length=1, max_length=32)


class ApplicationAnswer(AnswerField):
    answer: Text
    approved: StrictBool = False


class AnswerDraft(AnswerField):
    session: str = Field(min_length=1, max_length=128)
    include_pdf: StrictBool = False


@router.post("/{key}/draft-answer")
async def draft_answer(key: str, value: AnswerDraft, request: Request):
    state = request.app.state
    return await state.preparations.draft(state, key, value.version, value.field, value.session, value.include_pdf)


@router.post("/{key}/skip-question")
async def skip_question(key: str, value: AnswerField, request: Request):
    return request.app.state.preparations.skip_question(key, value.version, value.field)


@router.post("/{key}/form-question")
async def form_question(key: str, value: FormVersion, request: Request):
    return {"question": request.app.state.preparations.next_question(key, value.version)}


@router.post("/{key}/form-answer")
async def form_answer(key: str, value: ApplicationAnswer, request: Request):
    state = request.app.state
    return await state.preparations.answer(state, key, value.version, value.field, value.answer, value.approved)


@router.post("/{key}/show-form")
async def show_form(key: str, value: FormVersion, request: Request):
    return await request.app.state.preparations.show(key, value.version)


class Handoff(FormVersion):
    confirmed: StrictBool


@router.post("/{key}/take-control")
async def take_control(key: str, value: Handoff, request: Request):
    if not value.confirmed:
        raise HTTPException(403, "Confirm manual control for this application first.")
    return await request.app.state.preparations.take_control(request.app.state, key, value.version)


class Preparation(FormVersion):
    visual: StrictBool = False
    embedded: StrictBool = False
    authorized: StrictBool


@router.post("/{key}/prepare")
async def prepare_form(key: str, value: Preparation, request: Request):
    if not value.authorized:
        raise HTTPException(403, "Authorize this job and PDF first.")
    state = request.app.state
    with state.career.engine.connect() as conn:
        job = load(conn, key)
    if job.get("ats") in {"workday","icims"} and job.get("thread"):
        return await state.job_flow.prepare(job,value.version,visual=value.visual)
    return await state.preparations.start(state, key, value.version, embedded=value.embedded)
