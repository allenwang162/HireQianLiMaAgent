"""APP-025. Workday review only. Do not advance, sign, certify or submit."""

import asyncio
import re
import time
from base64 import b64decode
from hashlib import sha256
from urllib.parse import urlsplit

from sqlalchemy import select

from backend import opportunities as db
from backend.job_browser import Stop, same, VISIBLE, verify
from backend.salary import annual_range
from backend.tailoring import plan

FORM = r"""() => {
 const shown=e=>e && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
 const find=s=>Array.from(document.querySelectorAll(s)).find(shown);
 const text=s=>find(s)?.innerText.trim()||'';
 const body=document.body?.innerText||'';
 if(find('iframe[title*="challenge" i],[data-captcha],.g-recaptcha')||
    /verify you are human|complete the security check/i.test(body))return 'CAPTCHA_REQUIRED';
 if(find('input[type=password],input[autocomplete=one-time-code],[data-automation-id=signInForm]')||
    /sign in to (continue|apply)/i.test(body))return 'LOGIN_REQUIRED';
 if(/no longer accepting applications|position (?:has been|is) closed/i.test(body))return 'CLOSED';
 if(/you (?:have )?already applied/i.test(body))return 'ALREADY_APPLIED';
 if(find('[data-automation-id=resumeUpload], [data-automation-id=fileUploadDropZone], [data-resume-upload]'))return 'UPLOAD';
 if([...document.querySelectorAll('button,a,[role=button]')].some(e=>shown(e)&&/^Autofill with Resume$/i.test(e.innerText.trim())))return 'CHOOSE';
 return false;
}"""


def approved(state, f):
    from backend.apply import load

    with state.career.engine.connect() as conn:
        job = load(conn, f["key"])
        version = conn.scalar(
            select(db.versions.c.payload)
            .where(db.versions.c.job_id == f["key"])
            .order_by(db.versions.c.created.desc())
            .limit(1)
        )
        if (
            not version
            or version["id"] != f["version"]
            or job["history"]
            or job["url"] != f["posting"]["url"]
            or job.get("application_link", job["url"]) != f["ats_url"]
            or job["thread"] != f["thread"]
        ):
            raise Stop("IDENTITY_MISMATCH")
        pdf = b64decode(db.get(conn, db.artifacts, version["id"] + ".pdf") or "")
    base = state.resume_store.active()
    if (
        not base
        or base["id"] != version.get("base")
        or not pdf
        or sha256(pdf).hexdigest() != version["checksums"].get("pdf")
        or (
            version.get("fingerprint")
            and version["fingerprint"] != plan(state, job)["fingerprint"]
        )
    ):
        raise Stop("IDENTITY_MISMATCH")
    contact = state.career.setting("contact:" + base["id"])
    if not contact or contact.get("resume_id") != base["id"]:
        raise Stop("IDENTITY_MISMATCH")
    return pdf, contact


async def confirm_identity(page, f):
    if (
        urlsplit(page.url).scheme != "https"
        or urlsplit(page.url).netloc != urlsplit(f["ats_url"]).netloc
    ):
        raise Stop("IDENTITY_MISMATCH")
    if page.url == f["ats_url"]:
        posting = await page.evaluate(VISIBLE)
        if posting and posting["state"] == "POSTING":
            verify(f["identity"], posting, page.url)
            return
    # Workday can keep the posting behind a modal or move to a localized
    # application path. Require the same tenant, job ID and visible title.
    if urlsplit(page.url).hostname == "huntington.wd12.myworkdayjobs.com":
        req = re.escape(f["requisition"])
        if re.fullmatch(
            r"/(?:[a-z]{2}-[A-Z]{2}/)?HNBcareers/job/[^/]+/[^/]+_"
            + req
            + r"/apply/autofillWithResume/?",
            urlsplit(page.url).path,
        ):
            heading = page.get_by_text(f["identity"]["title"], exact=True).filter(
                visible=True
            )
            if (
                await heading.count() == 1
                and f["identity"]["company"] == "Huntington National Bank"
            ):
                return
            raise Stop("IDENTITY_MISMATCH")
    fields = await page.evaluate("""()=>['[data-company],[data-automation-id=companyName]',
        '[data-job-title],[data-automation-id=jobPostingHeader],h1',
        '[data-requisition],[data-automation-id=jobPostingJobId],[data-automation-id=jobRequisitionId]']
        .map(s=>[...document.querySelectorAll(s)].find(e=>e.getClientRects().length)?.innerText.trim()||'')""")
    if (
        not fields[0]
        and page.url == f["ats_url"]
        and await page.evaluate(FORM) == "CHOOSE"
    ):
        # The modal hides Apply. Recheck the still-rendered posting controls.
        if urlsplit(page.url).hostname == "huntington.wd12.myworkdayjobs.com":
            heading = await page.locator(
                "[data-automation-id=jobPostingHeader]"
            ).inner_text(timeout=2000)
            req = await page.locator("[data-automation-id=requisitionId]").inner_text(
                timeout=2000
            )
            if (
                same(heading, f["identity"]["title"])
                and req.split()[-1] == f["requisition"]
                and f["identity"]["company"] == "Huntington National Bank"
            ):
                return
    if (
        not same(fields[0], f["identity"]["company"])
        or not same(fields[1], f["identity"]["title"])
        or not fields[2]
        or fields[2].split()[-1] != f["requisition"]
    ):
        raise Stop("IDENTITY_MISMATCH")


async def open_form(flow):
    f = flow.current
    b = flow.browser
    approved(flow.state, f)
    p = b.pages.get(f["thread"])
    if not p or p.is_closed():
        # Session lost while paused. Reopen the verified posting and recheck it.
        job = await flow.resolve()
        if (
            job["url"] != f["ats_url"]
            or db.digest(job["description"]) != f["description_hash"]
        ):
            raise Stop("IDENTITY_MISMATCH")
        p = b.pages[f["thread"]]
    b.human.discard(p)
    await p.bring_to_front()
    if p.url == f["ats_url"] and not await p.evaluate(FORM):
        await confirm_identity(p, f)
        apply = p.get_by_role("button", name=re.compile("^Apply( Now)?$", re.I)).or_(
            p.get_by_role("link", name=re.compile("^Apply( Now)?$", re.I))
        )
        if await apply.count() != 1 or await apply.evaluate(
            "e=>!!e.closest('form,[form],[formaction],[type=submit]')"
        ):
            raise Stop("IDENTITY_MISMATCH")
        p = await b.follow(p, apply, FORM)
        b.pages[f["thread"]] = p
    for _ in range(2):
        start = time.monotonic()
        observed = await (
            await p.wait_for_function(FORM, timeout=b.timeout)
        ).json_value()
        flow.trace(p.url, await p.title(), observed, start)
        if observed in {"LOGIN_REQUIRED", "CAPTCHA_REQUIRED"}:
            b.human.add(p)
            raise Stop(observed)
        if observed != "CHOOSE" and observed != "UPLOAD":
            raise Stop(observed)
        await confirm_identity(p, f)
        if observed == "UPLOAD":
            return
        choice = p.locator("a,button,[role=button]").filter(
            has_text=re.compile(r"^\s*Autofill with Resume\s*$", re.I), visible=True
        )
        if await choice.count() != 1 or await choice.evaluate(
            "e=>!e.closest('button[type=button],a,[role=button]')||!!e.closest('form,[form],[formaction],[type=submit]')"
        ):
            raise Stop("IDENTITY_MISMATCH")
        p = await b.follow(
            p, choice, "()=>{const s=(" + FORM + ")();return s&&s!=='CHOOSE'}"
        )
        b.pages[f["thread"]] = p
    raise Stop("TIMEOUT")


HUNTINGTON = "huntington.wd12.myworkdayjobs.com"
SCAN_PATH = "/wday/calypso/cxs/common/huntington/scanfile"


def huntington_upload_page(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.netloc == HUNTINGTON and bool(re.fullmatch(
        r"/(?:[a-z]{2}-[A-Z]{2}/)?HNBcareers/job/[^/]+/[^/]+_R[0-9]+/apply/autofillWithResume/?",u.path))


class FileTransfer:
    """Permit one dedicated same-origin multipart file endpoint. Reject all other mutations."""

    def __init__(self, page, pdf):
        self.page, self.pdf = page, pdf
        self.origin = urlsplit(page.url).netloc
        self.sent = False
        self.request = None
        self.source = page.url

    def permits(self, page, request):
        dest = urlsplit(request.url)
        if huntington_upload_page(page.url):
            allowed=dest.path==SCAN_PATH
        else:
            allowed=re.fullmatch(r"/(?:uploadResume|resumeUpload|attachments)",dest.path)
        if (
            dest.scheme != "https"
            or page != self.page
            or self.sent
            or request.method != "POST"
            or dest.query
            or dest.netloc != self.origin
            or urlsplit(page.url).netloc != self.origin
            or page.url!=self.source
            or not allowed
            or not request.headers.get("content-type", "").startswith(
                "multipart/form-data"
            )
            or self.pdf not in (request.post_data_buffer or b"")
        ):
            return False
        self.sent = True
        self.request = request
        return True


async def fill_form(flow):
    f = flow.current
    p = flow.browser.pages[f["thread"]]
    await confirm_identity(p, f)
    if await p.evaluate(FORM) != "UPLOAD":
        raise Stop("CHECK_TRANSFER")
    pdf, contact = approved(flow.state, f)
    area = p.locator(
        "[data-automation-id=resumeUpload], [data-automation-id=fileUploadDropZone], [data-resume-upload]"
    ).first
    file = area.locator("input[type=file]")
    if (
        await file.count() != 1
        or await file.evaluate("e=>e.files.length")
        or f.get("transfer_started")
    ):
        raise Stop("CHECK_TRANSFER")
    gate = FileTransfer(p, pdf)
    f["transfer_started"] = True
    flow.save()
    flow.browser.upload = gate
    try:
        async with p.expect_response(
            lambda r: r.request == gate.request, timeout=12000
        ) as response:
            await file.set_input_files(
                dict(name="Resume.pdf", mimeType="application/pdf", buffer=pdf),
                timeout=5000,
            )
        if not (await response.value).ok:
            raise Stop("CHECK_TRANSFER")
        await area.get_by_text("Resume.pdf", exact=True).wait_for(timeout=6000)
        await p.locator(
            "[data-automation-id=resumeParsing],[aria-busy=true]"
        ).first.wait_for(state="hidden", timeout=8000)
    finally:
        flow.browser.upload = None
    await confirm_identity(p, f)
    fields = []
    name = contact["name"].split()
    values = {
        "Full Name": contact["name"],
        "Email": contact.get("email"),
        "Phone Number": contact.get("phone"),
    }
    if len(name) == 2:
        values.update({"First Name": name[0], "Last Name": name[1]})
    await confirm_identity(p, f)
    for label, value in values.items():
        box = p.get_by_label(label, exact=True)
        if await box.count() != 1 or not value or not await box.is_editable():
            continue
        if not await box.evaluate(
            "e=>e.tagName==='INPUT' && ['text','email','tel','url'].includes(e.type)"
        ):
            continue
        await confirm_identity(p, f)
        if await box.input_value() != value:
            await box.fill(value, timeout=2500)
        if await box.input_value() == value:
            fields.append(label)
    await confirm_identity(p, f)
    return dict(fields=fields, remaining=[])


SALARY = "Expected annual base salary (USD)"
PROFILE = {"LinkedIn Profile": "linkedin", "GitHub Profile": "github",
           "Other Website / Portfolio": "portfolio"}


async def vacant(page, label):
    box = page.get_by_label(label, exact=True)
    if await box.count() != 1 or not await box.is_visible() or not await box.is_editable():
        return None
    if not await box.evaluate("""(e,salary)=>e.tagName==='INPUT' && !e.value &&
        (e.type==='text'||e.type===(salary?'number':'url'))""", label == SALARY):
        return None
    return await box.element_handle(timeout=1500)


def checked_answer(label, value):
    from fastapi import HTTPException
    from backend import form_answers as fa

    if label == SALARY:
        if not re.fullmatch(r"[1-9][0-9]{3,6}", value):
            raise HTTPException(422, "Enter the annual USD amount in digits, without commas.")
        return value
    if value == fa.BLANK:
        raise HTTPException(422, "Choose Skip to leave this field blank.")
    return fa.validate(PROFILE[label], value)


def remember_answer(store, job, label, value):
    from backend import form_answers as fa
    from backend.schemas import ReviewInput

    if label != SALARY:
        return fa.remember(store, job, PROFILE[label], value)
    payload = dict(question=label, answer=value, applicability="Posting " + job["board"] + "/" + job["id"])
    record = store.add_record("answer", payload, {"type":"application_chat","field":"salary"})
    store.review("answer", record["record_id"], ReviewInput(expected_revision=1, decision="approved"))


async def enter_answer(page, f, label, handle, value):
    await confirm_identity(page, f)
    if await page.evaluate(FORM) in {"LOGIN_REQUIRED","CAPTCHA_REQUIRED","ALREADY_APPLIED","CLOSED"}:
        raise Stop("CHECK_TRANSFER")
    current = await vacant(page, label)
    if not current or not await current.evaluate("(e,old)=>e===old", handle):
        raise Stop("IDENTITY_MISMATCH")
    await handle.fill(value, timeout=2500)
    await confirm_identity(page, f)
    if not await handle.evaluate("(e,v)=>e.isConnected && e.value===v && e.validity.valid", value):
        raise Stop("CHECK_TRANSFER")
    f["review"]["fields"].append(label)


async def review_fields(flow):
    from uuid import uuid4
    from fastapi import HTTPException
    from backend.application_choices import approved as scoped
    from backend import form_answers as fa

    f = flow.current
    page = flow.browser.pages[f["thread"]]
    await confirm_identity(page, f)
    if await page.evaluate(FORM) in {"LOGIN_REQUIRED","CAPTCHA_REQUIRED","ALREADY_APPLIED","CLOSED"}:
        raise Stop("CHECK_TRANSFER")
    job = f["posting"]
    saved = scoped(flow.store, job)
    for row in flow.store.records("answer"):
        data = row["payload"]
        if data.get("applicability") == "Application profile" and row["status"] != "pending":
            saved.setdefault(data["question"], data["answer"] if row["status"] == "approved" else "")
    review = f["review"]
    review["remaining"] = []
    for label in (SALARY, *PROFILE):
        if label in f.get("handled", []) or label in review["fields"]:
            continue
        handle = await vacant(page, label)
        if not handle:
            continue
        value = saved.get(label)
        if value == fa.BLANK:
            continue
        if value:
            try:
                value = checked_answer(label, value)
            except HTTPException:
                value = None
        if value:
            await enter_answer(page, f, label, handle, value)
            continue
        if "question" not in review:
            token = uuid4().hex
            flow.waiting_field = (token, handle)
            review["question"] = dict(label=label, token=token, posting_only=label == SALARY)
            if label == SALARY:
                pay = annual_range(job.get("pay") or "")
                review["remaining"].append("Confirm salary for this posting." +
                    (" Published range " + pay if pay else ""))
    unanswered = await page.evaluate("""()=>[...document.querySelectorAll('input,textarea,select')].some(
        e=>e.getClientRects().length && !e.disabled && !['button','submit','file','hidden'].includes(e.type) &&
        (['checkbox','radio'].includes(e.type)?!e.checked:!e.value))""")
    if unanswered and "question" not in review:
        review["remaining"].append("Check unanswered fields in the employer browser.")
