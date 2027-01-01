"""Workday form controls. Guarded navigation lives in workday_steps."""

import asyncio
import re
import time
from base64 import b64decode
from hashlib import sha256
from urllib.parse import unquote, urlsplit

from sqlalchemy import select

from backend import opportunities as db
from backend.job_browser import Stop, same, VISIBLE, verify
from backend.salary import annual_range
from backend.tailoring import plan

PROFILE_GATE = r"""() => {
 const buttons=[...document.querySelectorAll('button,[role=button],a')].filter(
   e=>e.getClientRects().length&&getComputedStyle(e).visibility==='visible');
 return buttons.some(e=>/^continue with workday candidate profile$/i.test(e.innerText.trim()));
}"""

PROFILE_HINT = (
    "Workday is offering a reusable Candidate Profile. Continuing accepts its terms and authorizes "
    "profile sharing. Choose Use a Different Sign-In Method if you prefer the employer login. "
    "After signing in, select Continue here."
)

FORM = r"""() => {
 const shown=e=>e && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
 const find=s=>Array.from(document.querySelectorAll(s)).find(shown);
 const text=s=>find(s)?.innerText.trim()||'';
 const body=document.body?.innerText||'';
 if(find('iframe[title*="challenge" i],[data-captcha],.g-recaptcha')||
    /verify you are human|complete the security check/i.test(body))return 'CAPTCHA_REQUIRED';
 if((""" + PROFILE_GATE + r""")())return 'LOGIN_REQUIRED';
 if(find('input[type=password],input[autocomplete=one-time-code],[data-automation-id=signInForm]')||
    /sign in to (continue|apply)/i.test(body))return 'LOGIN_REQUIRED';
 if(/no longer accepting applications|position (?:has been|is) closed/i.test(body))return 'CLOSED';
 if(/you (?:have )?already applied/i.test(body))return 'ALREADY_APPLIED';
 if(/something (?:went|is) wrong/i.test(body)&&/please refresh the page/i.test(body))return 'PAGE_ERROR';
 if(find('[data-automation-id=resumeUpload], [data-automation-id=fileUploadDropZone], [data-resume-upload]'))return 'UPLOAD';
 if([...document.querySelectorAll('button,a,[role=button]')].some(e=>shown(e)&&/^Autofill with (?:a |my )?(?:Resume|CV)(?:\/CV)?$/i.test(e.innerText.trim())))return 'CHOOSE';
 if([...document.querySelectorAll('button,a,[role=button]')].some(e=>shown(e)&&/^Apply Manually$/i.test(e.innerText.trim())))return 'MANUAL';
 if([...document.querySelectorAll('h1,h2,h3,[role=heading]')].some(e=>shown(e)&&/^My Information$/i.test(e.innerText.trim()))&&find('input:not([type=hidden])'))return 'CONTACT';
 if(find('[role=dialog]')&&/apply manually|use my last application|start your application/i.test(body))return 'FORM_HELP';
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


class IdentityStop(Stop):
    def __init__(self, check):
        super().__init__("IDENTITY_MISMATCH")
        self.check = check


def workday_path(url):
    return re.sub(r"^/[a-z]{2}-[A-Z]{2}/", "/", urlsplit(url).path).rstrip("/")


def route_shape(url, f):
    """Only expose recognized path labels and comparisons with public job data."""
    if urlsplit(url)[:2] != urlsplit(f["ats_url"])[:2]:
        return "other origin"
    known = workday_path(f["ats_url"]).strip("/").split("/")
    labels = {v: v for v in ("job", "apply", "autofillWithResume", "applyManually")}
    labels[known[0]] = "site"
    labels[known[-1]] = "role"
    if len(known) == 4:
        labels[known[2]] = "location"
    req = f["requisition"]
    def tag(part):
        if part in labels:
            return labels[part]
        if part == req:
            return "req"
        if req and part.endswith("_" + req):
            return "same-req"
        return "other"
    return "/".join(tag(v) for v in workday_path(url).strip("/").split("/")[:9])


def posting_variant(original, candidate):
    """One optional location segment. Never decode a separator into the route."""
    site, separator, role = original.partition("/job/")
    prefix = site + separator
    if not separator or not candidate.startswith(prefix):
        return False
    parts = candidate[len(prefix):].split("/")
    if parts[-1] != role.rsplit("/", 1)[-1]:
        return False
    if len(parts) == 1:
        return True
    if len(parts) != 2 or not 0 < len(parts[0]) <= 512:
        return False
    location = unquote(parts[0])
    return bool(re.fullmatch(r"[\w.,() &'~-]+", location) and any(c.isalnum() for c in location))


def application_binding(url, f):
    """Bind only the observed same-site job path, never a query, fragment or draft ID."""
    posting = f["ats_url"]
    if urlsplit(url)[:2] != urlsplit(posting)[:2] or urlsplit(url).scheme != "https":
        return None
    site, sep, role = workday_path(posting).partition("/job/")
    slug = role.rsplit("/", 1)[-1]
    if not sep or not f.get("requisition") or not slug.endswith("_" + f["requisition"]):
        return None
    route = workday_path(url)
    base = re.sub(r"/apply(?:/autofillWithResume|/applyManually)?$", "", route)
    if base == route or not posting_variant(workday_path(posting), base):
        return None
    return db.digest(str((f["thread"], f["version"], posting, route)))


async def confirm_identity(page, f):
    if (
        urlsplit(page.url).scheme != "https"
        or urlsplit(page.url).netloc != urlsplit(f["ats_url"]).netloc
    ):
        raise IdentityStop("employer domain")
    if page.url == f["ats_url"]:
        posting = await page.evaluate(VISIBLE)
        if posting and posting["state"] == "POSTING":
            verify(f["identity"], posting, page.url)
            return
    # Workday can keep the posting behind a modal or move to a localized
    # application path. Require the same tenant, job ID and visible title.
    path = workday_path
    original = path(f["ats_url"])
    current = path(page.url)
    if "/apply/" in current or current.endswith("/apply"):
        # APP-036. A localized redirect can omit the location segment.
        # Require independent route evidence for any location variation.
        base = re.sub(r"/apply(?:/autofillWithResume|/applyManually)?$", "", current)
        req = f["requisition"]
        if (base == current or not req or not original.endswith("_" + req)
                or f["identity"]["company"] != f["posting"]["company"]
                or f["identity"]["req"] != req):
            raise IdentityStop("application path or requisition")
        back = page.get_by_role("link", name="Back to Job Posting", exact=True)
        # Read the live control without clicking it or persisting any URLs.
        links = await back.evaluate_all("""els=>els.map(e=>{
            const raw=e.getAttribute('href')?.trim();
            return !raw || raw==='#' ? null : new URL(raw, e.baseURI).href;
        })""")
        site, separator, role = original.partition("/job/")
        kind = "BACK_ABSENT"
        if links:
            if any(item != links[0] for item in links):
                raise IdentityStop("conflicting posting links")
            link = links[0]
            if link is None:
                kind = "BACK_CONTROL"
            else:
                if urlsplit(link)[:2] != urlsplit(f["ats_url"])[:2]:
                    raise IdentityStop("posting link origin")
                target = path(link)
                if target != original and not posting_variant(original, target):
                    raise IdentityStop("posting link site, role or requisition")
                kind = "BACK_EXACT" if target == original else "BACK_ALIAS"
        if base != original:
            if not posting_variant(original, base):
                if not base.startswith(site + separator):
                    raise IdentityStop("career site path after sign-in")
                if not base.endswith("_" + req):
                    raise IdentityStop("requisition in the signed-in URL")
                raise IdentityStop("role slug in the signed-in URL")
            if kind not in {"BACK_EXACT", "BACK_ALIAS"}:
                binding = f.get("application_binding")
                # Workday drops the entry method after parsing or reopening a draft.
                # Compare prior digests locally. Never navigate to a synthesized URL.
                candidates = [application_binding(page.url, f)] if binding else []
                if binding and current.endswith("/apply"):
                    observed = urlsplit(page.url)
                    for method in ("autofillWithResume", "applyManually"):
                        prior = observed._replace(path=current + "/" + method)
                        candidates.append(application_binding(prior.geturl(), f))
                if not binding or binding not in candidates:
                    raise IdentityStop("location variant against the pre-login route or posting link")
                kind = "ROUTE_CONFIRMED"
        title = f["identity"]["title"]
        heading = page.get_by_text(title, exact=True).filter(visible=True)
        if await heading.count() != 1:
            # Workday may split a heading over multiple inline spans.
            candidates = page.locator("h1:visible,h2:visible,h3:visible,[role=heading]:visible")
            titles = await candidates.all_inner_texts()
            if " ".join(title.split()) not in {" ".join(t.split()) for t in titles}:
                raise IdentityStop("visible job title")
        if path(page.url) != current or urlsplit(page.url)[:2] != urlsplit(f["ats_url"])[:2]:
            raise IdentityStop("page after navigation")
        return kind
    fields = await page.evaluate("""()=>['[data-company],[data-automation-id=companyName]',
        '[data-job-title],[data-automation-id=jobPostingHeader],h1',
        '[data-requisition],[data-automation-id=jobPostingJobId],[data-automation-id=jobRequisitionId]']
        .map(s=>[...document.querySelectorAll(s)].find(e=>e.getClientRects().length)?.innerText.trim()||'')""")
    if (
        not fields[0]
        and page.url == f["ats_url"]
        and await page.evaluate(FORM) in {"CHOOSE", "MANUAL"}
    ):
        # The modal hides Apply. Recheck the still-rendered posting controls.
        if original.endswith("_" + f["requisition"]):
            heading = page.locator("[data-automation-id=jobPostingHeader]")
            req = page.locator("[data-automation-id=requisitionId]")
            if (await heading.count() == 1 and await req.count() == 1 and
                    same(await heading.inner_text(timeout=2000), f["identity"]["title"]) and
                    (await req.inner_text(timeout=2000)).split()[-1:] == [f["requisition"]] and
                    f["identity"]["company"] == f["posting"]["company"]):
                return
    if (
        not same(fields[0], f["identity"]["company"])
        or not same(fields[1], f["identity"]["title"])
        or not fields[2]
        or fields[2].split()[-1] != f["requisition"]
    ):
        raise Stop("IDENTITY_MISMATCH")


async def handoff_hint(page):
    """Expose only allowlisted navigation states, never free-form employer copy."""
    if not page or page.is_closed():
        return "The application window closed. Select Continue to recheck the job."
    kind = await page.evaluate(r"""()=>{
      const shown=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
      const has=s=>[...document.querySelectorAll(s)].some(shown);
      const text=document.body?.innerText||'';
      if(/network error|something (?:went|is) wrong|temporarily unavailable/i.test(text))return 'error';
      if(/apply manually/i.test(text))return 'manual';
      if(/apply with|autofill with|start your application/i.test(text))return 'options';
      if(has('[data-automation-id=legalNotice]')&&has('[data-automation-id=legalNoticeDeclineButton]'))return 'notice';
      if(/apply manually|use my last application|start your application/i.test(text))return 'options';
      if(has('input[type=file]'))return 'file';
      if(has('iframe'))return 'embedded';
      return '';
    }""")
    return {
        "manual": "Choose Apply Manually for this job in Workday. Sign in if needed, then return on My Information.",
        "notice": "Check the cookie notice in Workday and choose your preference. Then select Continue here.",
        "error": "Workday reported a problem. Check the page before continuing. I haven’t selected a file.",
        "options": "Workday is asking how to apply. Choose the résumé upload option if available, then return here. Leave submission to final review.",
        "file": "I can see an unfamiliar upload control. Check the step and leave the file unselected.",
        "embedded": "The employer page contains an embedded step. Complete any required sign-in in the browser.",
    }.get(kind)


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
        decline = p.locator('[data-automation-id=legalNotice] button[data-automation-id=legalNoticeDeclineButton]:visible')
        if await decline.count() == 1 and await decline.evaluate(r"""e=>
            /^decline$/i.test(e.innerText.trim()) && !e.form && e.type!=='submit' &&
            /optional analytics cookies/i.test(e.closest('[data-automation-id=legalNotice]').innerText)"""):
            await decline.click(timeout=2000)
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
        if f.get("requisition"):
            f["route_shape"] = route_shape(p.url, f)
        flow.trace(p.url, await p.title(), observed, start)
        if observed in {"LOGIN_REQUIRED", "CAPTCHA_REQUIRED"}:
            b.human.add(p)
            raise Stop(observed)
        if observed == "PAGE_ERROR":
            await confirm_identity(p, f)
            if (not f.get("recovery_attempted") and not f.get("transfer_started")
                    and "/apply/" in urlsplit(p.url).path
                    and not await p.locator("input:visible,textarea:visible,select:visible,[contenteditable=true]:visible").count()):
                f["recovery_attempted"] = True
                flow.save()
                flow.trace(p.url, "", "REFRESH_ONCE", time.monotonic())
                await p.reload(wait_until="domcontentloaded", timeout=b.timeout)
                await p.wait_for_function(FORM, timeout=b.timeout)
                await confirm_identity(p, f)
                return await open_form(flow)
            raise Stop("FORM_HELP")
        if observed not in {"CHOOSE", "MANUAL", "CONTACT", "UPLOAD"}:
            raise Stop(observed)
        match = await confirm_identity(p, f)
        if match:
            flow.trace(p.url, "", match, time.monotonic())
        if observed in {"UPLOAD", "CONTACT"}:
            return
        label = (r"^\s*Apply Manually\s*$" if observed == "MANUAL" else
                 r"^\s*Autofill with (?:a |my )?(?:Resume|CV)(?:/CV)?\s*$")
        choice = p.locator("a,button,[role=button]").filter(
            has_text=re.compile(label, re.I), visible=True
        )
        if await choice.count() != 1 or await choice.evaluate(
            "e=>!e.closest('button[type=button],a,[role=button]')||!!e.closest('form,[form],[formaction],[type=submit]')"
        ):
            raise Stop("IDENTITY_MISMATCH")
        f.pop("application_binding", None)
        p = await b.follow(
            p, choice, "()=>{const s=(" + FORM + ")();return s&&s!=='" + observed + "'}"
        )
        b.pages[f["thread"]] = p
        binding = application_binding(p.url, f)
        if binding:
            f["application_binding"] = binding
            flow.trace(p.url, "", "ROUTE_BOUND", time.monotonic())
    raise Stop("FORM_HELP")


HUNTINGTON = "huntington.wd12.myworkdayjobs.com"
SCAN_PATH = "/wday/calypso/cxs/common/huntington/scanfile"


def huntington_upload_page(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.netloc == HUNTINGTON and bool(re.fullmatch(
        r"/(?:[a-z]{2}-[A-Z]{2}/)?HNBcareers/job/(?:[^/]+/)?[^/]+_R[0-9]+/apply/autofillWithResume/?",u.path))


class FileTransfer:
    """Permit one dedicated same-origin multipart file endpoint. Reject all other mutations."""

    def __init__(self, page, pdf, *, experience=False):
        self.experience = experience
        self.page, self.pdf = page, pdf
        self.origin = urlsplit(page.url).netloc
        self.sent = False
        self.request = None
        self.source = page.url

    def permits(self, page, request):
        dest = urlsplit(request.url)
        if self.experience:
            allowed = (self.origin == HUNTINGTON and dest.path == SCAN_PATH and
                       request.frame == page.main_frame and not request.redirected_from and
                       request.resource_type in {"xhr", "fetch"})
        elif huntington_upload_page(page.url):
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


async def upload_blocker(page):
    """Only fixed explanations leave the browser. Never return filenames or form text."""
    if not huntington_upload_page(page.url):
        return "The browser URL doesn’t match the supported Huntington upload route."
    if await page.evaluate(FORM) != "UPLOAD":
        return "The upload screen is no longer active."
    return await page.evaluate(r"""()=>{
      const visible=e=>e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
      const inputs=document.querySelectorAll('input[type=file]');
      if(inputs.length!==1)return 'I couldn’t identify exactly one file input.';
      const input=inputs[0];
      if(input.disabled)return 'The file input is disabled.';
      if(input.files.length)return 'The browser already has a selected file.';
      const area=input.closest('[data-automation-id=resumeUpload],[data-automation-id=fileUploadDropZone],[data-resume-upload]');
      if(!area || !visible(area) || !/select\s+file/i.test(area.innerText))
        return 'I couldn’t match the file input to a visible Select file control.';
      const any=s=>[...document.querySelectorAll(s)].some(visible);
      const text=document.body.innerText;
      if(/\.(pdf|docx?|txt|html?)\b/i.test(text) ||
         any('[data-automation-id=delete-file],[aria-label*="remove file" i]'))
        return 'The page shows a possible attachment.';
      if(/upload failed|network error/i.test(text) || any('[aria-invalid=true]') ||
         [...document.querySelectorAll('[role=alert]')].some(e=>visible(e)&&e.innerText.trim()))
        return 'Workday shows an alert or validation error.';
      if(/\buploading\b/i.test(text.replace(/by uploading your resume or CV/gi,'')) || any('[aria-busy=true],progress,[data-automation-id=resumeParsing]') ||
         [...document.querySelectorAll('[role=progressbar]')].some(e=>visible(e) &&
            (area.contains(e) || !/application (steps|progress)/i.test(e.getAttribute('aria-label')||''))))
        return 'A progress indicator is still active.';
      return '';
    }""")


async def empty_upload(page):
    return not await upload_blocker(page)


async def fill_form(flow, *, retry_empty=False):
    f = flow.current
    p = flow.browser.pages[f["thread"]]
    await confirm_identity(p, f)
    initial = await p.evaluate(FORM)
    if retry_empty and (initial != "UPLOAD" or f.get("retry_used") or not f.get("transfer_started")
                        or not await empty_upload(p)):
        raise Stop("FIELD_HELP")
    if initial == "CONTACT":
        approved(flow.state, f)
        return dict(fields=[], remaining=[], attachment_pending=True)
    if initial != "UPLOAD":
        raise Stop("CHECK_TRANSFER")
    pdf, contact = approved(flow.state, f)
    area = p.locator(
        "[data-automation-id=resumeUpload], [data-automation-id=fileUploadDropZone], [data-resume-upload]"
    ).first
    file = area.locator("input[type=file]")
    if (
        await area.locator('[data-automation-id=delete-file]:visible, [aria-label*="remove file" i]:visible').count()
        or await area.get_by_text(re.compile(r"\.(pdf|docx?)\b", re.I)).filter(visible=True).count()
        or await file.count() != 1
        or await file.evaluate("e=>e.files.length")
        or (f.get("transfer_started") and not retry_empty)
    ):
        raise Stop("CHECK_TRANSFER")
    from backend.workday_control import bind, save_pdf
    bind(flow, p)
    path = save_pdf(flow.store.private_dir, f, pdf)
    saved_pdf = path.read_bytes()
    if saved_pdf != pdf:
        raise Stop("CHECK_TRANSFER")
    if retry_empty:
        await confirm_identity(p, f)
        if not await empty_upload(p):
            raise Stop("FIELD_HELP")
        f["retry_used"] = True
    gate = FileTransfer(p, pdf)
    f["transfer_started"] = True
    flow.save()
    if getattr(flow, "activity", None):
        flow.activity.record("browser", "upload", "started", f["thread"])
    flow.browser.upload = gate
    try:
        async with p.expect_response(
            lambda r: r.request == gate.request, timeout=12000
        ) as response:
            await file.set_input_files(
                dict(name="Resume.pdf", mimeType="application/pdf", buffer=saved_pdf),
                timeout=5000,
            )
        if not (await response.value).ok:
            raise Stop("CHECK_TRANSFER")
        await area.get_by_text("Resume.pdf", exact=True).wait_for(timeout=6000)
        await p.locator(
            "[data-automation-id=resumeParsing],[aria-busy=true]"
        ).first.wait_for(state="hidden", timeout=8000)
        if getattr(flow, "activity", None):
            flow.activity.record("browser", "upload", "scan_received" if huntington_upload_page(gate.source) else "completed", f["thread"])
    finally:
        flow.browser.upload = None
    await confirm_identity(p, f)
    fields = await fill_contacts(p, f, contact)
    return dict(fields=fields, remaining=[])


async def fill_contacts(p, f, contact, preserve=False):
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
        if await box.count() != 1 or not value or not await box.is_visible() or not await box.is_editable():
            continue
        if not await box.evaluate(
            "e=>e.tagName==='INPUT' && ['text','email','tel','url'].includes(e.type)"
        ):
            continue
        await confirm_identity(p, f)
        if await box.input_value() != value:
            if preserve and await box.input_value():
                continue
            await box.fill(value, timeout=2500)
        if await box.input_value() == value:
            fields.append(label)
    await confirm_identity(p, f)
    return fields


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


async def watch_manual_edit(handle):
    """Keep the last trusted input in this field's closure only until the question ends."""
    return await handle.evaluate_handle("""e=>{
      let edited=null;
      const listen=event=>{
        if(event.isTrusted && event.target===e && ['text','number','url'].includes(e.type))
          edited=e.value;
      };
      e.addEventListener('input',listen,true);
      return {
        matches:()=>edited!==null && edited===e.value,
        stop:()=>{edited=null;e.removeEventListener('input',listen,true)}
      };
    }""")


async def manual_answer(page, f, label, handle, watch):
    from fastapi import HTTPException

    if label not in (SALARY, *PROFILE) or await page.evaluate(FORM) in {
        "LOGIN_REQUIRED", "CAPTCHA_REQUIRED", "ALREADY_APPLIED", "CLOSED"
    }:
        raise Stop("CHECK_TRANSFER")
    box = page.get_by_label(label, exact=True)
    if await box.count() != 1 or not await box.is_visible() or not await box.is_editable():
        raise HTTPException(409, "Return to the original field or skip it for manual review.")
    result = await box.evaluate("""(e,[h,watch,salary])=>{
        if(e!==h || !e.isConnected || e.tagName!=='INPUT' || !e.validity.valid ||
            !e.value.trim() || !['text',salary?'number':'url'].includes(e.type) ||
            /password|one-time-code|cc-/i.test(e.autocomplete))return null;
        return {value:watch.matches()?e.value:null};
    }""", [handle, watch, label == SALARY])
    if not result:
        raise HTTPException(409, "I couldn't verify that edit. Check the field or skip it.")
    await confirm_identity(page, f)
    return result["value"]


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
        if label in f.get("handled", []):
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
            review.setdefault("reused", []).append(label)
            continue
        if "question" not in review:
            token = uuid4().hex
            flow.waiting_field = (token, handle, await watch_manual_edit(handle))
            review["question"] = dict(label=label, token=token, posting_only=label == SALARY)
            if label == SALARY:
                pay = annual_range(job.get("pay") or "")
                review["remaining"].append("Confirm salary for this posting." +
                    (" Published range " + pay if pay else ""))
    if not review.get("question"):
        from backend.workday_questions import collect
        await collect(flow, page)
    unanswered = await page.evaluate(UNANSWERED)
    if unanswered and "question" not in review:
        review["remaining"].append("Check unanswered fields in the employer browser.")


UNANSWERED = r"""()=>[...document.querySelectorAll('input,textarea,select,[role=combobox],[role=checkbox],[role=radiogroup]')].some(
        e=>e.getClientRects().length && !e.matches(':disabled,[aria-disabled=true]') &&
        !['button','submit','file','hidden'].includes(e.type) &&
        (e.required || e.matches('[aria-required=true],[aria-invalid=true]') ||
         !(/\boptional\b/i.test([e.getAttribute('aria-label'),...[...(e.labels||[])].map(l=>l.innerText)].join(' ')) &&
           ['text','url','tel','textarea','email'].includes(e.type))) &&
        (e.getAttribute('role')==='radiogroup' ? !e.querySelector('[aria-checked=true],:checked') :
         e.getAttribute('role')==='checkbox' ? e.getAttribute('aria-checked')!=='true' :
        (e.type==='radio'? ![...document.querySelectorAll('input[type=radio]')].some(r=>
         r.checked&&r.form===e.form&&r.name&&r.name===e.name):e.type==='checkbox'?!e.checked:!e.value?.trim())))"""
