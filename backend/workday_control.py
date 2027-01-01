"""APP-039. Per-tab browser capabilities for a verified application."""
import os
import re
from urllib.parse import urlsplit

from backend.job_browser import Stop


def save_pdf(root, f, data):
    """Write an immutable, private local copy. The approved artifact remains authoritative."""
    def label(value):
        return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")[:60] or "Job"

    part = root
    job = label(f["posting"]["company"]) + "_" + label(f["requisition"])
    for component in ("Applications", job, label(f["version"])):
        part = part / component
        if part.is_symlink():
            raise Stop("CHECK_TRANSFER")
        part.mkdir(mode=0o700, exist_ok=True)
    path = part / (label(f["posting"]["title"]) + ".pdf")
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(data)
    except FileExistsError:
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            raise Stop("CHECK_TRANSFER")
    return path


def application_scope(path):
    """Compare visible job identity independently of locale and wizard mode."""
    match = re.fullmatch(
        r"/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)/job/(?:([\w.%~-]+)/)?([^/]+)/apply"
        r"(?:/autofillWithResume|/applyManually)?/?", path)
    if not match:
        return None
    site, city, role = match.groups()
    city = re.sub(r"(?:%2[Cc]|,)(-[A-Z]{2})$", r"\1", city or "")
    return site, city, role


class Draft:
    """Only structured draft operations, never a generic application write."""
    def __init__(self, page, thread, *, recovery=False):
        self.thread = thread
        self.source = urlsplit(page.url)
        if recovery:
            # Only arm the exact posting's application path. The posting itself cannot write.
            path = self.source.path.rstrip("/")
            if not re.fullmatch(r"/(?:[a-z]{2}-[A-Z]{2}/)?[\w-]+/job/.+", path) or "/apply" in path:
                raise Stop("IDENTITY_MISMATCH")
            self.source = self.source._replace(path=path + "/apply")
        self.draft = None

    def permits(self, page, request):
        self.reason = "DRAFT_SCOPE"
        dest = urlsplit(request.url)
        src = self.source
        current = urlsplit(page.url)
        if (src.scheme != "https" or not src.netloc.endswith(".myworkdayjobs.com")
                or current[:2] != src[:2] or dest[:2] != src[:2]
                or dest.query or dest.fragment or request.frame != page.main_frame
                or request.redirected_from or request.resource_type not in {"fetch", "xhr"}
                or request.method not in {"POST", "PUT", "PATCH"}):
            return False
        scope = application_scope(src.path)
        if not scope or scope != application_scope(current.path):
            return False
        tenant = re.escape(src.hostname.split(".")[0])
        site_name = re.escape(scope[0])
        self.reason = "DRAFT_ROUTE"
        prefix = rf"/wday/(?:calypso/)?cxs/{tenant}/{site_name}/(?:jobApplication|applications)"
        if src.hostname == "huntington.wd12.myworkdayjobs.com" and scope[0] == "HNBcareers":
            prefix = rf"(?:{prefix}|/wday/calypso/cxs/jobApplication/{tenant}(?:/{site_name})?)"
        match = re.fullmatch(
            prefix + r"/([a-f0-9]{32}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})/"
            r"(contactInformation|contact|myInformation|workExperience|education|applicationQuestions|resume|attachments|parseResume|validate)",
            dest.path, re.I)
        if not match:
            return False
        self.reason = "DRAFT_ID"
        if self.draft not in (None, match[1]):
            return False
        self.reason = "DRAFT_FORMAT"
        media = request.headers.get("content-type","").partition(";")[0].strip().lower()
        if media != "application/json":
            return False
        try:
            body = request.post_data_json
        except Exception:
            return False
        self.reason = "DRAFT_BODY"
        if not isinstance(body, dict) or not body:
            return False

        def safe(obj):
            if isinstance(obj, list):
                return all(map(safe, obj))
            if isinstance(obj, dict):
                return all(not re.search("submit|final|action|operation|status|consent|signature|password|certify", key, re.I)
                           and safe(value) for key,value in obj.items())
            return not (isinstance(obj, str) and re.fullmatch(
                r"\s*(?:submit|finalize|finish)(?:[ _-]*application)?\s*", obj, re.I))
        if not safe(body):
            return False
        self.draft = match[1]
        self.reason = ""
        return True


def bind(flow, page):
    """Call only after live identity and version validation."""
    browser = flow.browser
    if hasattr(browser, "drafts") and "/apply" in urlsplit(page.url).path:
        old = browser.drafts.get(page)
        if old is None or old.thread != flow.current["thread"]:
            browser.drafts[page] = Draft(page, flow.current["thread"])


async def contacts(flow, page, profile):
    from backend import computer_use as cu, workday
    snap = await page.evaluate(cu.OBSERVE)
    matches = await cu.mappings(flow, snap) if flow.current.get("visual") else cu.candidates(snap)[0]
    values = {k: profile.get(k) for k in ("name","email","phone")}
    parts = (profile.get("name") or "").split()
    if len(parts) == 2:
        values.update(first=parts[0], last=parts[1])
    fields = []
    for index, key in matches.items():
        if not values.get(key) or list(matches.values()).count(key) != 1:
            continue
        await workday.confirm_identity(page, flow.current)
        control = page.locator("input").nth(index)
        handle = await control.element_handle(timeout=1500)
        if not handle or await page.evaluate(cu.OBSERVE) != snap:
            break
        if not await handle.evaluate("e=>!e.value && ['text','email','tel'].includes(e.type) && !e.closest('[role=dialog]')"):
            continue
        await handle.fill(values[key], timeout=2000)
        if await handle.input_value() == values[key]:
            fields.append(key)
        fresh = await page.evaluate(cu.OBSERVE)
        if cu.candidates(fresh) != cu.candidates(snap):
            break
        snap = fresh
    return fields


RESUME_CONTROL = r"""() => [...document.querySelectorAll('button,a,[role=button]')].some(
 e=>e.getClientRects().length && /^(continue|resume) (my )?application$/i.test(e.innerText.trim()))"""


async def recover(browser, page, f):
    """Only enter a verified posting or explicitly resume its existing application."""
    from backend import workday
    from backend.workday_steps import STEP
    from playwright.async_api import TimeoutError as BrowserTimeout

    origin = urlsplit(f["ats_url"])[:2]
    thread = f["thread"]
    for action in ("Apply", "Resume", "Inspect"):
        if page is not browser.pages.get(thread) or urlsplit(page.url)[:2] != origin:
            raise Stop("IDENTITY_MISMATCH")
        visible = await page.evaluate(workday.VISIBLE)
        if visible and visible["state"] in {"CLOSED","ALREADY_APPLIED","LOGIN_REQUIRED","CAPTCHA_REQUIRED"}:
            return visible["state"]
        state = await page.evaluate(workday.FORM)
        if state in {"CLOSED", "ALREADY_APPLIED", "CAPTCHA_REQUIRED", "LOGIN_REQUIRED", "PAGE_ERROR"}:
            return state
        if "/apply" in urlsplit(page.url).path:
            await workday.confirm_identity(page, f)
            info = await page.evaluate(STEP)
            if info["issue"] or info["ambiguous"]:
                return "CHECK"
            if state == "UPLOAD":
                area = page.locator('[data-automation-id=resumeUpload], [data-automation-id=fileUploadDropZone], [data-resume-upload]').first
                if await area.get_by_text("Resume.pdf", exact=True).is_visible():
                    return "ATTACHED"
                return "CHECK_FILE"
            if info["step"]:
                return "FORM"
        if action == "Inspect":
            return "CHECK"
        if action == "Apply":
            targets = []
            home = await candidate_home(page, f, targets)
            if home == "DRAFT_FOUND" and targets:
                if page.url != f["ats_url"]:
                    return "CHECK"
                await workday.confirm_identity(page, f)
                gate = Draft(page, thread, recovery=True)
                if application_scope(urlsplit(targets[0]).path) != application_scope(gate.source.path):
                    return "CHECK"
                browser.drafts.setdefault(page, gate)
                await page.goto(targets[0], wait_until="domcontentloaded", timeout=12000)
                await page.wait_for_function(workday.FORM, timeout=12000)
                continue
            if home == "PRIOR":
                return home
        resume = await page.evaluate(RESUME_CONTROL)
        if page.url != f["ats_url"]:
            return "CHECK"
        if not resume and (action != "Apply" or state):
            return home if state in {"CHOOSE","MANUAL","FORM_HELP"} else "CHECK"
        if not resume or action == "Apply":
            await workday.confirm_identity(page, f)
        elif await page.get_by_text(f["identity"]["title"], exact=True).filter(visible=True).count() != 1:
            return "CHECK"
        pattern = r"^(continue|resume) (my )?application$" if resume else r"^apply( now| for this job| for this position)?$"
        button = page.locator('button:visible,a:visible,[role=button]:visible').filter(has_text=re.compile(pattern,re.I))
        if await button.count() != 1 or not await button.evaluate(r"""e=>
            !e.closest('form,[type=submit],[formaction],[form],[aria-disabled=true]') &&
            !e.disabled && !/submit|finalize|finish/i.test([e.title,e.id,e.name,e.getAttribute('aria-label')].join(' ')) &&
            (!e.href || new URL(e.href).origin===location.origin)"""):
            return "CHECK"
        # Workday can issue saves before follow returns or while the owner signs in.
        if hasattr(browser, "drafts") and page not in browser.drafts:
            browser.drafts[page] = Draft(page, thread, recovery=True)
        condition = "()=>("+workday.FORM+")()"
        if not resume:
            condition += "||("+RESUME_CONTROL+")()"
        try:
            target = await browser.follow(page, button, condition)
        except BrowserTimeout:
            return "CHECK"
        if urlsplit(target.url)[:2] != origin:
            raise Stop("IDENTITY_MISMATCH")
        browser.pages[thread] = page = target
        await page.bring_to_front()
        if resume:
            # An explicit resume control must never be clicked twice.
            if await page.evaluate(RESUME_CONTROL):
                return "CHECK"
    return "CHECK"


async def candidate_home(page, f, targets=None):
    """Inspect a linked Candidate Home without navigating the application away."""
    from urllib.parse import urljoin
    from playwright.async_api import TimeoutError as BrowserTimeout
    from backend.workday import FORM

    link = page.get_by_role("link", name="Candidate Home", exact=True)
    if await link.count() != 1:
        return "CHOICES"
    href = await link.get_attribute("href")
    if not href:
        return "CHOICES"
    target = urljoin(page.url, href)
    u = urlsplit(target)
    if (u[:2] != urlsplit(f["ats_url"])[:2] or u.query or u.fragment or
            not re.fullmatch(r"/(?:[a-z]{2}-[A-Z]{2}/)?[\w-]+/(?:userHome|candidateHome)/?", u.path, re.I)):
        return "CHOICES"
    tab = await page.context.new_page()
    try:
        await tab.goto(target, wait_until="domcontentloaded", timeout=10000)
        if tab.url != target:
            return "CHOICES"
        result = await tab.wait_for_function(r"""([req,title])=>{
          const state=(""" + FORM + r""")();
          if(['LOGIN_REQUIRED','CAPTCHA_REQUIRED'].includes(state))return 'HOME_LOGIN';
          const rows=[...document.querySelectorAll('tr,[role=row],li,[data-automation-id=applicationCard]')]
            .filter(e=>e.getClientRects().length && e.innerText.split(/[^a-zA-Z0-9_-]/).includes(req)
             && e.innerText.replace(/\s+/g,' ').includes(title));
          if(rows.length!==1)return false;
          const text=[...rows[0].childNodes].map(n=>n.innerText??n.textContent).join(" ");
          if(/\b(submitted|under review|application received|rejected|withdrawn)\b/i.test(text))return 'PRIOR';
          if(/\b(draft|in progress|continue application)\b/i.test(text)){
            const links=[...rows[0].querySelectorAll('a[href]')].filter(a=>a.getClientRects().length &&
              /^(continue|resume)( my)? application$/i.test(a.innerText.trim()));
            return links.length===1 ? {href:links[0].href} : 'DRAFT_FOUND';
          }
          return false;
        }""", arg=[f["requisition"], f["identity"]["title"]], timeout=4500)
        value = await result.json_value() if tab.url == target else "CHOICES"
        if isinstance(value, dict):
            href = value["href"]
            dest = urlsplit(href)
            if targets is not None and dest[:2] == u[:2] and not dest.query and not dest.fragment:
                targets.append(href)
            return "DRAFT_FOUND"
        return value
    except BrowserTimeout:
        return "CHOICES"
    finally:
        await tab.close()
        await page.bring_to_front()


async def saved_attachment(page, pdf, area=None):
    """Check only an existing Workday résumé link on the verified form."""
    from hashlib import sha256
    from urllib.parse import urljoin
    from playwright.async_api import Error
    if area is None:
        area = page.locator('[data-automation-id=resumeUpload]:visible, [data-resume-upload]:visible, [data-automation-id=fileUploadDropZone]:visible').first
    if not await area.count():
        return "UNSEEN"
    if await area.locator('[aria-busy=true]:visible,progress:visible,[role=alert]:visible').count():
        return "UNSEEN"
    name = area.get_by_text(re.compile(r"^[^\n]+\.pdf$", re.I)).filter(visible=True)
    if await name.count() != 1:
        return "UNSEEN"
    link = area.get_by_role("link", name=re.compile(r"\.pdf$", re.I)).filter(visible=True)
    if await link.count() != 1:
        return "NAME_ONLY"
    url = urljoin(page.url, await link.get_attribute("href") or "")
    dest = urlsplit(url)
    if (dest[:2] != urlsplit(page.url)[:2] or dest.scheme != "https" or dest.fragment or dest.query
            or not re.fullmatch(r"/wday/(?:calypso/)?cxs/(?:[\w-]+/){1,6}(?:resume|attachments?|download)/[a-f0-9-]{32,36}(?:/download)?", dest.path, re.I)):
        return "NAME_ONLY"
    try:
        response = await page.context.request.get(url, timeout=6000, max_redirects=0)
        try:
            if response.status != 200 or response.headers.get("content-type","").split(";")[0] != "application/pdf":
                return "NAME_ONLY"
            return "MATCH" if sha256(await response.body()).digest() == sha256(pdf).digest() else "DIFFERENT"
        finally:
            await response.dispose()
    except Error:
        return "NAME_ONLY"


async def experience_area(page):
    """Only identify a visible, explicitly labelled résumé section, never a generic attachment."""
    from backend.workday_steps import STEP
    from backend import workday
    if urlsplit(page.url).netloc != workday.HUNTINGTON:
        return None
    info = await page.evaluate(STEP)
    if info["step"] != "My Experience" or any(info[k] for k in ("issue","ambiguous","protectedStep","final")):
        return None
    heading = page.get_by_text(re.compile(r"^\s*R[eé]sum[eé](?:\s*(?:/|or)\s*CV)?\s*\*?\s*$", re.I)).filter(visible=True)
    if not await heading.count():
        heading = page.locator('[data-automation-id="formField-resume"]:visible, [aria-label="Resume/CV"]:visible')
    if await heading.count() != 1:
        return None
    area = heading.locator("xpath=ancestor-or-self::*[.//input[@type='file'] or .//*[@data-automation-id='delete-file'] or .//a[@download]][1]")
    if await area.count() != 1 or not await area.evaluate("""e=>!e.matches('body,html,main,form') &&
            !e.querySelector('input:not([type=file],[type=hidden]),select,textarea') &&
            !/cover letter|additional documents/i.test(e.innerText)"""):
        return None
    return area


async def experience_empty(area):
    return await area.evaluate(r"""e=>{
      const inputs=e.querySelectorAll('input[type=file]');
      const shown=x=>x.getClientRects().length && getComputedStyle(x).visibility!=='hidden';
      return shown(e) && inputs.length===1 && !inputs[0].disabled && inputs[0].files.length===0 &&
        /\bselect\s+file\b/i.test(e.innerText) &&
        !inputs[0].matches(':disabled,[aria-disabled=true]') &&
        !e.querySelector('[role=alert], [data-automation-id*=attachment i], [data-automation-id*=fileName i]') &&
        !/\.(pdf|docx?|rtf|txt|html?)\b|uploading|failed|remove|delete|error/i.test(e.innerText) &&
        !e.querySelector('[data-automation-id=delete-file],[download],[aria-label*="remove" i],[aria-label*="delete" i],[aria-busy=true],progress,[role=progressbar]') &&
        ![...e.querySelectorAll('a,button,[role=button]')].some(x=>shown(x)&&!/^select file$/i.test(x.innerText.trim()));
    }""")


async def inspect_draft(page):
    """Wait through transient rendering, returning only bounded state codes to chat."""
    from asyncio import sleep
    from backend.workday_steps import STEP
    for attempt in range(9):
        info = await page.evaluate(STEP)
        if info["final"] or info["protectedStep"] or info["step"] == "Review":
            return "PERSONAL_REVIEW", None
        if info["ambiguous"] or info["issue"]:
            reason = "PAGE_ALERT"
        elif info["step"] == "My Experience":
            area = await experience_area(page)
            if area is not None:
                if not await experience_empty(area):
                    return "INSPECT", area
                # Do not trust an empty skeleton while the attachment list mounts.
                await sleep(0.35)
                fresh = await experience_area(page)
                if fresh is not None and await experience_empty(fresh):
                    return "EMPTY_EXPERIENCE", fresh
            reason = "NO_SECTION"
        elif info["step"] == "My Information":
            return "CONTACT_STEP", None
        elif info["step"] == "Autofill with Resume":
            return "INSPECT", None
        else:
            reason = "UNSEEN"
        if attempt < 8:
            await sleep(0.25)
    return reason, None


async def upload_experience(flow, f, page, area, pdf):
    from backend import workday, opportunities as db
    from playwright.async_api import Error
    if f.get("experience_attempt") or not await experience_empty(area):
        return "CHECK"
    control = await area.locator('input[type=file]').element_handle(timeout=1500)
    await workday.confirm_identity(page, f)
    current = await experience_area(page)
    if (current is None or not control or not await experience_empty(current)
            or not await current.evaluate("(e,input)=>e.querySelector('input[type=file]')===input", control)
            or not await control.evaluate("e=>e.isConnected && !e.files.length")
            or workday.approved(flow.state, f)[0] != pdf):
        return "CHECK"
    gate = workday.FileTransfer(page, pdf, experience=True)
    f["experience_attempt"] = True
    with flow.store.engine.begin() as conn:
        db.put(conn, db.workflows, f["thread"], f, job_id=f["key"])
    existing = flow.browser.drafts.get(page)
    if not existing or existing.thread != f["thread"]:
        flow.browser.drafts[page] = Draft(page, f["thread"])
    flow.browser.upload = gate
    try:
        async with page.expect_response(lambda r:r.request == gate.request, timeout=15000) as pending:
            await control.set_input_files(dict(name="Resume.pdf",mimeType="application/pdf",buffer=pdf), timeout=4000)
        if not (await pending.value).ok:
            return "BLOCKED"
        await area.get_by_text("Resume.pdf",exact=True).wait_for(timeout=8000)
        await workday.confirm_identity(page,f)
        if f["thread"] in flow.browser.write_blocks:
            return "BLOCKED"
        for _ in range(8):
            current = await experience_area(page)
            if current is not None:
                result = await saved_attachment(page, pdf, current)
                if result in {"MATCH", "DIFFERENT"}:
                    return result
            await page.wait_for_timeout(350)
        return "UNCERTAIN"
    except Error:
        return "UNCERTAIN"
    finally:
        flow.browser.upload = None


async def open_sign_in(browser, page, f):
    """Focus the owner's pinned tab. Only open a login entry, never post credentials."""
    from backend import workday
    from urllib.parse import urljoin

    origin = urlsplit(f["ats_url"])[:2]
    if (browser.pages.get(f["thread"]) is not page or page.is_closed()
            or origin[0] != "https" or urlsplit(page.url)[:2] != origin):
        raise Stop("IDENTITY_MISMATCH")
    await page.bring_to_front()
    browser.human.add(page)
    if await page.locator('input[type=password]:visible,input[autocomplete=one-time-code]:visible').count():
        return "PRIVATE_LOGIN"
    # Leave dialogs and in-progress drafts exactly where the owner left them.
    if page.url != f["ats_url"] or await page.locator('[role=dialog]:visible,form:visible input:visible').count():
        return "OWNER_BROWSER"
    await workday.confirm_identity(page, f)
    entry = page.locator("button:visible,a:visible,[role=button]:visible").filter(
        has_text=re.compile(r"^\s*sign\s*in\s*$", re.I))
    if await entry.count() != 1:
        return "OWNER_BROWSER"
    handle = await entry.element_handle(timeout=1500)
    if not handle or not await handle.evaluate(r"""e=>e.isConnected &&
        !e.closest('form,[form],[formaction],[type=submit],[aria-disabled=true],[disabled],[target=_blank]') &&
        /^sign\s*in$/i.test((e.getAttribute('aria-label')||e.innerText).trim()) &&
        !/submit|finish|register/i.test([e.id,e.name,e.title,e.value].join(' '))"""):
        return "OWNER_BROWSER"
    href = await handle.get_attribute("href")
    if href:
        url = urlsplit(urljoin(page.url, href))
        if url[:2] != origin or not re.search(r"/(?:login|signin)/?$", url.path, re.I):
            return "OWNER_BROWSER"
    if page.url != f["ats_url"]:
        return "OWNER_BROWSER"
    await handle.click(timeout=3500)
    return "OWNER_BROWSER"
