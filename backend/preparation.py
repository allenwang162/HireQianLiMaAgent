"""APP-001–008. Isolated browser preparation, with no submission transport."""
import asyncio
from base64 import b64decode, b64encode
from dataclasses import dataclass
from hashlib import sha256
import re
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from playwright.async_api import async_playwright
from sqlalchemy import insert, select

from backend import opportunities as db, form_answers as fa
from backend.database import now
from backend.job_sources import board_from_link
from backend import application_choices as choices
from backend.salary import watch_salary
from backend.tailoring import plan


@dataclass(frozen=True, repr=False)
class Packet:
    job: dict
    version: str
    contact: dict
    pdf: bytes


def packet(state, key, version):
    from backend.apply import load
    with state.career.engine.connect() as conn:
        job = load(conn, key)
        latest = conn.scalar(select(db.versions.c.payload).where(
            db.versions.c.job_id == key).order_by(db.versions.c.created.desc()).limit(1))
        if job["history"] or not latest or latest["id"] != version or latest["job"] != key:
            raise HTTPException(409, "Check application history and the latest saved resume.")
        encoded = db.get(conn, db.artifacts, version + ".pdf")
    if not job["verified"] or board_from_link(job["url"]) != (job["board"], job["id"]):
        raise HTTPException(409, "Reimport the official verified posting first.")
    provider, board = job["board"].split(":", 1)
    urls = {"ashby": f"https://jobs.ashbyhq.com/{board}/{job['id']}/application",
            "greenhouse": f"https://job-boards.greenhouse.io/{board}/jobs/{job['id']}"}
    if urls.get(provider) != job["url"]:
        raise HTTPException(409, "Only direct Ashby and Greenhouse application forms are supported.")
    if not encoded:
        raise HTTPException(409, "Save a reviewed PDF for this job before preparing.")
    data = b64decode(encoded)
    if sha256(data).hexdigest() != latest["checksums"].get("pdf"):
        raise HTTPException(409, "The saved PDF failed verification.")
    base = state.resume_store.active()
    contact = state.career.setting("contact:" + base["id"]) if base else None
    if not contact or contact.get("resume_id") != base["id"] or not contact.get("email"):
        raise HTTPException(409, "Review and save your contact information first.")
    if latest.get("base", base["id"]) != base["id"] or (
            latest.get("fingerprint") and latest["fingerprint"] != plan(state, job)["fingerprint"]):
        raise HTTPException(409, "Career evidence changed. Review the resume again.")
    return Packet(job, version, contact, data)


def verify_live(job):
    from backend.apply import Posting, read_posting
    current = read_posting(Posting(url=job["url"]))
    if not current or any(current.get(k) != job.get(k) for k in (
            "url", "board", "id", "title", "company", "location", "description", "req")):
        raise HTTPException(409, "Posting unavailable or changed. Recheck the official job before continuing.")


STORAGE = {
    "greenhouse": "https://grnhse-prod-jben-us-east-1.s3.amazonaws.com/",
    "ashby": "https://ashbyhq-infra-prd-main-app-uploaded-files-us-east-1.s3.us-east-1.amazonaws.com/",
}
PRESIGN = "https://boards.greenhouse.io/uncacheable_attributes/presigned_fields"
GRAPH = "https://jobs.ashbyhq.com/api/non-user-graphql"


class Gate:
    """Allow one PDF and narrowly scoped draft updates. No submission transport."""
    def __init__(self, item):
        self.item = item
        self.provider, self.board = item.job["board"].split(":")
        self.form = self.location = self.upload_handle = None
        self.link_started = False
        self.expected = {}
        self.acknowledged = set()
        self.city = None
        self.loading = True
        self.armed = self.handle = self.sent = self.uploaded = False
        self.storage_ready = asyncio.Event()

    def allows_value(self, data):
        """Only the pinned draft mutation for the live posting and an approved value."""
        if not self.form or set(data) != {"operationName", "query", "variables"}:
            return False
        digest = sha256(" ".join(data["query"].split()).encode()).hexdigest()
        if data["operationName"] == "ApiSetFormValueToFile":
            if (digest != "8fd52c0c0a12411030a5f629bbb6327f55d7d89e0acf56ebac52dd9af622de1e"
                    or self.link_started or not self.uploaded or not self.upload_handle
                    or data["variables"] != dict(organizationHostedJobsPageName=self.board,
                        formRenderIdentifier=self.form[0], formDefinitionIdentifier=self.form[1],
                        path="_systemfield_resume", fileHandle=self.upload_handle)):
                return False
            self.link_started = True
            return True
        if digest != "7382d07a32c73e1d3c8b673ca0d7fac12962c1eaa499b85c322346b9fce3dbe8":
            return False
        args = data["variables"]
        path, value = args["path"], args["value"]
        if args != dict(organizationHostedJobsPageName=self.board, path=path, value=value,
                        formRenderIdentifier=self.form[0], formDefinitionIdentifier=self.form[1]):
            return False
        if path == "_systemfield_location" and self.location:
            return value == dict(text=self.location, providerLocationId="/".join(
                part.lower().replace(" ", "_") for part in reversed(self.location.split(", "))))
        if path == "_systemfield_resume":
            return False
        return path in self.expected and type(value) is type(self.expected[path]) and value == self.expected[path]

    def allowed(self, req):
        url = urlsplit(req.url)
        if url.scheme != "https":
            return False
        if (self.provider == "greenhouse" and req.method == "GET" and not url.query
                and url.netloc == "job-boards.cdn.greenhouse.io" and req.resource_type == "fetch"
                and re.fullmatch(r"/locales/[a-zA-Z-]+/[a-z_]+[.][a-zA-Z0-9_-]+[.]json", url.path)):
            return True
        if req.method == "GET" and self.loading:
            if self.provider == "greenhouse" and req.url.split("?")[0] == PRESIGN and req.resource_type == "fetch":
                return True
            if req.is_navigation_request():
                if url.netloc == "www.recaptcha.net" and url.path.startswith("/recaptcha/") and req.frame.parent_frame:
                    return True
                return req.url == self.item.job["url"]
            hosts = {"jobs.ashbyhq.com", "cdn.ashbyprd.com"} if self.provider == "ashby" else {
                "job-boards.greenhouse.io", "job-boards.cdn.greenhouse.io", "boards.greenhouse.io"}
            if self.provider == "ashby" and url.netloc == "cdn.ashbyprd.com":
                return True
            return url.netloc in hosts | {"www.recaptcha.net", "www.gstatic.com"} and (
                req.resource_type in {"script", "stylesheet", "image", "font", "media"})
        if self.provider == "ashby" and req.method == "POST" and req.url.split("?")[0] == GRAPH:
            data = req.post_data_json
            # Pin the read-only autocomplete document. A changed operation needs review.
            if data.get("operationName") in ("ApiSetFormValue", "ApiSetFormValueToFile"):
                return self.allows_value(data)
            if data.get("operationName") == "ApiAutocompleteGeoLocation":
                query = " ".join(data["query"].split())
                return (set(data) == {"operationName", "query", "variables"}
                        and sha256(query.encode()).hexdigest() == "4058fc27deae44f6f791cd16881fbe4ff23b0448686f3438274a40dac15d1dad"
                        and data["variables"] == dict(text=self.city or "", locationTypes=["Country", "Region", "City"]))
        if req.method != "POST" or self.sent:
            return False
        if self.provider == "ashby" and url._replace(query="").geturl() == GRAPH:
            data = req.post_data_json
            op, args = data["operationName"], data["variables"]
            query = " ".join(data["query"].split())
            if args.get("organizationHostedJobsPageName") != self.board:
                return False
            if self.loading:
                return (op in {"ApiOrganizationFromHostedJobsPageName", "ApiJobPosting"}
                        and query.startswith("query " + op + "(") and "mutation" not in query
                        and args.get("jobPostingId", self.item.job["id"]) == self.item.job["id"])
            if (self.armed and not self.handle and op == "ApiCreateFileUploadHandle"
                    and query.startswith("mutation ApiCreateFileUploadHandle(")
                    and query.count("{") == 2 and query.count(":") == 11
                    and "{ fileUploadHandle: createFileUploadHandle(" in query
                    and query.endswith("{ handle url fields __typename } }")
                    and args == dict(organizationHostedJobsPageName=self.board,
                                     fileUploadContext="NonUserFormEngine", filename="Resume.pdf",
                                     contentType="application/pdf", contentLength=len(self.item.pdf))):
                self.handle = True
                return True
        if (self.armed and req.url == STORAGE[self.provider]
                and (self.provider != "ashby" or self.handle)
                and req.headers.get("content-type", "").startswith("multipart/form-data")
                and b'name="success_action_redirect"' not in (req.post_data_buffer or b"").lower()
                and self.item.pdf in (req.post_data_buffer or b"")):
            self.sent = True
            return True
        return False

    async def route(self, route):
        try:
            req = route.request
            if self.allowed(req):
                if req.method == "GET" and urlsplit(req.url).netloc == "cdn.ashbyprd.com":
                    return await route.continue_()
                # Greenhouse tracks native XHR upload progress. Replaying a response
                # leaves its progress indicator at zero even for a successful POST.
                if self.provider == "greenhouse" and req.url == STORAGE["greenhouse"]:
                    return await route.continue_()
                response = await route.fetch(max_redirects=0, timeout=15000)
                if 300 <= response.status < 400:
                    return await route.abort()
                if req.url == STORAGE[self.provider]:
                    self.uploaded = response.ok
                if req.method == "POST" and req.url.split("?")[0] == GRAPH and response.ok:
                    body = await response.json()
                    payload = body.get("data") or {}
                    op = req.post_data_json["operationName"]
                    if op == "ApiJobPosting":
                        posting = payload.get("jobPosting") or {}
                        form = posting.get("applicationForm") or {}
                        if posting.get("id") == self.item.job["id"] and form.get("id") and form.get("sourceFormDefinitionId"):
                            self.form = (form["id"], form["sourceFormDefinitionId"])
                    elif op == "ApiCreateFileUploadHandle":
                        self.upload_handle = (payload.get("fileUploadHandle") or {}).get("handle")
                    elif op in ("ApiSetFormValue", "ApiSetFormValueToFile") and not body.get("errors"):
                        result = payload.get("setFormValueToFile" if op.endswith("File") else "setFormValue") or {}
                        if result.get("id") == self.form[0] and not result.get("errorMessages"):
                            self.acknowledged.add(req.post_data_json["variables"]["path"])
                await route.fulfill(response=response)
                if req.url.split("?")[0] == PRESIGN and response.ok:
                    self.storage_ready.set()
                return
        except Exception:
            pass
        await route.abort()


async def check_page(page, job):
    heading = page.locator("h1")
    if (page.url != job["url"] or await heading.count() != 1
            or (await heading.inner_text()).strip() != job["title"]):
        raise HTTPException(409, "The form does not match the approved posting.")
    if await page.locator('input[type=password]:visible, input[autocomplete=one-time-code]:visible, '
                          'iframe[title*="challenge" i]:visible, .g-recaptcha:visible').count():
        raise HTTPException(409, "Login or verification is required. Continue manually.")


async def verify_attachment(page, gate):
    await check_page(page, gate.item.job)
    area = page
    if gate.provider == "ashby":
        area = page.locator('[data-field-path="_systemfield_resume"]')
    names = area.get_by_text(re.compile(r"^Resume[.]pdf$"))
    if (not gate.uploaded or (gate.form and "_systemfield_resume" not in gate.acknowledged)
            or await names.count() != 1 or not await names.is_visible()
            or await page.get_by_text(choices.NETWORK, exact=True).first.is_visible()):
        raise HTTPException(409, "Attachment unconfirmed. Check the employer form before retrying.")


async def fill(page, gate, recheck):
    job, contact = gate.item.job, gate.item.contact
    ashby = gate.provider == "ashby"
    file = page.locator("#_systemfield_resume" if ashby else "#resume")
    await file.wait_for(state="attached", timeout=25000)
    await check_page(page, job)
    gate.loading = False
    if ashby and not gate.form:
        raise HTTPException(409, "Cannot verify the application form. No file was sent.")
    fields = []
    name = contact.get("name", "").strip()
    if ashby:
        display = name
        if len(name.split()) == 2 and await page.get_by_label(
                re.compile(r"^Preferred First & Last Name[*]?$", re.I)).count() == 1:
            preferred = contact.get("preferred_name", "").strip()
            if preferred:
                display = preferred if " " in preferred else preferred + " " + name.split()[-1]
        fields = [("name", page.locator("#_systemfield_name"), display),
                  ("email", page.locator("#_systemfield_email"), contact.get("email")),
                  ("preferred name", page.get_by_label(re.compile(r"^Preferred (?:First )?Name( \(if applicable\))?\*?$", re.I)),
                   contact.get("preferred_name")),
                  ("phone", page.get_by_label(re.compile(r"^Phone( Number)?\*?$", re.I)), contact.get("phone"))]
    else:
        if len(name.split()) == 2:
            first, last = name.split()
            fields.extend([("first name", page.locator("#first_name"), first),
                           ("last name", page.locator("#last_name"), last)])
        fields.extend([("email", page.locator("#email"), contact.get("email")),
                       ("phone", page.locator("#phone"), contact.get("phone"))])
    await recheck()
    async def check_fields(candidates):
        matched = []
        for label, field, value in candidates:
            if not (value and await field.count() == 1 and await field.is_visible()
                    and await field.is_editable() and await field.evaluate(
                        "e=>e.tagName==='INPUT' && ['text','email','tel'].includes(e.type)")):
                continue
            if not await field.input_value():
                await field.scroll_into_view_if_needed()
                identifier = await field.get_attribute("id")
                if ashby and identifier and re.fullmatch(r"[a-f0-9-]{36}", identifier):
                    gate.expected[identifier] = value
                await field.fill(value)
            actual = await field.input_value()
            if actual == value or (label == "phone" and re.sub(r"\D", "", actual) == re.sub(r"\D", "", value)):
                matched.append(label)
        return matched

    if ashby:
        gate.expected.update({key: value for key, value in (
            ("_systemfield_name", display), ("_systemfield_email", contact.get("email"))) if value})
    filled = await check_fields(fields)
    await check_page(page, job)
    await recheck()
    if not filled or await file.count() != 1 or await file.get_attribute("type") != "file":
        raise HTTPException(409, "Unrecognized form. No file was attached.")
    gate.armed = True
    await file.set_input_files(dict(name="Resume.pdf", mimeType="application/pdf", buffer=gate.item.pdf))
    try:
        await page.get_by_text("Resume.pdf", exact=False).first.wait_for(timeout=12000)
    except Exception:
        if gate.sent:
            raise HTTPException(409, "File transfer attempted. Attachment display unconfirmed. Check before retrying.") from None
        raise HTTPException(409, "The form did not accept the file. No upload request was released.") from None
    for _ in range(100):
        if gate.uploaded:
            break
        await asyncio.sleep(.15)
    gate.armed = False
    if not gate.uploaded:
        if not gate.sent:
            raise HTTPException(409, "Unrecognized upload route. No PDF was sent.")
        raise HTTPException(409, "Upload status unconfirmed. Check the form before retrying.")
    await check_page(page, job)
    await recheck()
    # Resume parsers may remount or replace contact fields. Only restore blanks.
    await check_fields([row for row in fields if row[0] in filled])
    # Some upload handlers complete after the attachment is displayed.
    await asyncio.sleep(.8)
    await check_page(page, job)
    await recheck()
    if gate.form:
        for _ in range(40):
            if "_systemfield_resume" in gate.acknowledged:
                break
            await asyncio.sleep(.1)
    await verify_attachment(page, gate)
    remaining = await check_fields(fields)
    gate.needs_review = [name for name in filled if name not in remaining]
    return remaining


async def install_submit_guard(page):
    return await page.evaluate_handle("""()=>{
      const block=e=>{e.preventDefault(); e.stopImmediatePropagation()};
      document.addEventListener('submit',block,true);
      return ()=>document.removeEventListener('submit',block,true);
    }""")


async def open_page(browser, gate, *, inspect_only=False, minimize=None):
    context = await browser.new_context(service_workers="block", accept_downloads=False)
    await context.route("**/*", gate.route)
    await context.route_web_socket("**/*", lambda socket: socket.close())
    page = await context.new_page()
    if minimize:
        await minimize(page, "minimized")
    def storage_response(response):
        if gate.sent and response.url == STORAGE[gate.provider] and response.request.method == "POST":
            gate.uploaded = response.ok

    page.on("response", storage_response)
    page.set_default_timeout(5000)
    response = await page.goto(gate.item.job["url"], wait_until="domcontentloaded", timeout=25000)
    if not response or not response.ok:
        raise HTTPException(409, "Could not load the official form. Check the posting.")
    # Retain a handle in the driver only. A document replacement invalidates it.
    gate.guard = await install_submit_guard(page)
    if not inspect_only and gate.provider == "greenhouse":
        await asyncio.wait_for(gate.storage_ready.wait(), timeout=15)
    return page


def record(state, key, version, phase, fields=()):
    with state.career.engine.begin() as conn:
        conn.execute(insert(db.preparations).values(
            id=uuid4().hex, job_id=key, created=now(),
            payload=dict(version=version, phase=phase, fields=list(fields))))


# Only plain, visible, labelled text controls. Browser challenges, choices,
# signatures and file attachments always stay in the managed browser.
TEXT_FIELDS = r"""full => {
 const root=document.documentElement;
 const width=full?Math.max(innerWidth,root.scrollWidth):innerWidth;
 const height=full?Math.max(innerHeight,root.scrollHeight):innerHeight;
 const fields=[];
 for(const e of document.querySelectorAll('input,textarea')){
   if(!['text','email','tel','url','textarea'].includes(e.type)||!e.id||
      e.disabled||e.readOnly||e.closest('[hidden],[inert],[aria-hidden=true]')||
      e.getAttribute('role')==='combobox'||e.hasAttribute('list')||
      !e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}))continue;
   const label=(e.labels?.[0]?.innerText||e.getAttribute('aria-label')||e.placeholder||
     e.id.replace(/^_systemfield_/,'').replaceAll('_',' ')).trim();
   if(!label||label.length>400||/password|captcha|secret|one.time|signature|attest|security code|ssn|social security|credit card|cc-|verification code/i.test(
       [label,e.id,e.name,e.autocomplete].join(' ')))continue;
   const r=e.getBoundingClientRect(),left=r.left+(full?scrollX:0),top=r.top+(full?scrollY:0);
   if(r.width<32||r.height<14||left<0||top<0||left+r.width>width+1||top+r.height>height+1)continue;
   if(document.querySelectorAll('#'+CSS.escape(e.id)).length!==1)continue;
   fields.push({id:e.id,label,type:e.type,value:e.value,left:left/width,top:top/height,
                width:r.width/width,height:r.height/height});
   if(fields.length===60)break;
 }
 return fields;
}"""


async def additional_fields(page, item, known, gate=None):
    """Fill only blank, unambiguous recognized controls in a verified live form."""
    await check_page(page, item.job)
    rows = await page.evaluate(TEXT_FIELDS, True)
    keys = [fa.recognize(row["label"]) for row in rows]
    filled, pending = [], {}
    for key, row in zip(keys, rows):
        if not key or keys.count(key) != 1 or row["value"]:
            continue
        if row["type"] not in ({"textarea"} if key in fa.WRITTEN else {"text","url"}):
            continue
        if key == "story" and "share something you've built" not in (
                await page.locator("body").inner_text()).lower().replace("’","'"):
            continue
        value = known.get(key)
        if value == fa.BLANK:
            continue
        if not value:
            pending[key] = row["id"]
            continue
        await check_page(page, item.job)
        selector = await page.evaluate("id=>'#'+CSS.escape(id)", row["id"])
        field = await page.query_selector(selector)
        if not field or await field.input_value() or await field.evaluate("e=>e.type") != row["type"]:
            continue
        if gate and re.fullmatch(r"[a-f0-9-]{36}", row["id"]):
            gate.expected[row["id"]] = value
        await field.fill(value, timeout=3000)
        await field.evaluate("e=>e.blur()")
        if await field.input_value() == value:
            filled.append(key)
    await check_page(page, item.job)
    return filled, pending


class Sessions:
    def __init__(self):
        self.active = {}
        self.reviews = {}
        self.manual = {}
        self.guards = {}
        self.gates = {}
        self.watchers = {}
        self.views = {}
        self.pending = {}
        self.editors = {}
        self.edit_lock = asyncio.Lock()
        self.driver = None
        self.lock = asyncio.Lock()

    async def close(self):
        for browser in list(self.active.values()):
            if browser:
                await browser.close()
        if self.driver:
            await self.driver.stop()

    async def launch(self, *, headless):
        async with self.lock:
            if not self.driver:
                self.driver = await async_playwright().start()
        try:
            return await self.driver.chromium.launch(headless=headless, channel="msedge")
        except Exception:
            return await self.driver.chromium.launch(headless=headless)

    async def frame(self, key, version):
        """Return transient pixels and scoped text controls for an authorized form."""
        view = self.views.get(key)
        if not view or view[0] != version:
            return {"status": "unavailable"}
        _, page, job = view
        try:
            await check_page(page, job)
            settled = key in self.reviews
            # Bound full-page capture on unusually tall or wide forms.
            full = settled and await page.evaluate(
                "()=>document.documentElement.scrollHeight<=9000 && document.documentElement.scrollWidth<=1600")
            controls = await page.evaluate(TEXT_FIELDS, full) if settled else []
            image = await page.screenshot(type="jpeg", quality=77, full_page=full, timeout=2500)
            await check_page(page, job)
            if self.views.get(key) is view:
                public = []
                if settled:
                    bindings = {}
                    for field in controls:
                        token = uuid4().hex
                        bindings[token] = (field.pop("id"), field["label"], field["type"], full)
                        public.append(dict(field, token=token))
                    self.editors[key] = bindings
                return {"status": "review" if settled else "filling", "controls": public,
                        "image": b64encode(image).decode("ascii")}
        except Exception:
            pass
        return {"status": "unavailable"}

    async def edit(self, key, version, token, previous, value):
        """Edit one reviewed field without navigation, keyboard shortcuts or submission."""
        async with self.edit_lock:
            review = self.reviews.get(key)
            binding = self.editors.get(key, {}).get(token)
            stale = HTTPException(409, "Form changed. Refresh the application before editing.")
            if not binding or not review or review[0] != version:
                raise stale
            _, page, job = review
            identifier, label, kind, full = binding
            try:
                await check_page(page, job)
                controls = await page.evaluate(TEXT_FIELDS, full)
                if not any((c["id"], c["label"], c["type"], c["value"]) ==
                           (identifier, label, kind, previous) for c in controls):
                    raise stale
                # Resolve an element handle once. Never take selectors from the dashboard.
                selector = await page.evaluate("id=>'#'+CSS.escape(id)", identifier)
                field = await page.query_selector(selector)
                if (not field or await field.input_value() != previous or
                        await field.evaluate("e=>e.type") != kind or self.reviews.get(key) is not review):
                    raise stale
                await field.fill(value, timeout=2500)
                await field.evaluate("e=>e.blur()")
                await check_page(page, job)
                if await field.input_value() != value:
                    raise stale
                return {"updated": True}
            except Exception:
                raise stale from None

    def next_question(self, key, version):
        review = self.reviews.get(key)
        if not review or review[0] != version:
            raise HTTPException(409, "Reopen the matching application.")
        fields = self.pending.get(key, {})
        field = next((f for f in fields if f in fa.WRITTEN), next(iter(fields), None))
        return {"field": field, "label": fa.QUESTIONS[field],
                "posting_only": field in fa.WRITTEN} if field else None

    async def draft(self, state, key, version, field, session, include_pdf):
        from backend.answer_drafts import generate
        question = self.next_question(key, version)
        if not question or question["field"] != field or field not in fa.WRITTEN:
            raise HTTPException(409, "Reopen the current professional question.")
        review = self.reviews[key]
        await check_page(review[1], review[2])
        item = packet(state, key, version)
        result = await asyncio.to_thread(generate, state, item, field, session, include_pdf)
        if (self.reviews.get(key) is not review or self.next_question(key, version) != question
                or packet(state, key, version) != item):
            raise HTTPException(409, "Application changed. Reopen the question.")
        return result

    def skip_question(self, key, version, field):
        question = self.next_question(key, version)
        if not question or question["field"] != field:
            raise HTTPException(409, "The current question changed.")
        self.pending[key].pop(field)
        return {"question": self.next_question(key, version)}

    async def answer(self, state, key, version, field, text, approved=False):
        if field in fa.WRITTEN and not approved:
            raise HTTPException(403, "Review and approve the written answer before filling.")
        question = self.next_question(key, version)
        if not question or question["field"] != field:
            raise HTTPException(409, "This application question changed. Refresh first.")
        item = packet(state, key, version)
        value = fa.validate(field, text)
        _, page, job = self.reviews[key]
        await check_page(page, job)
        identifier = self.pending[key][field]
        rows = [r for r in await page.evaluate(TEXT_FIELDS, True) if fa.recognize(r["label"]) == field]
        if len(rows) != 1 or rows[0]["id"] != identifier or rows[0]["value"]:
            raise HTTPException(409, "This field changed. Check the form before continuing.")
        if value != fa.BLANK:
            if field in fa.WRITTEN and rows[0]["type"] != "textarea":
                raise HTTPException(409, "The application field changed.")
            gate = self.gates.get(key)
            if gate and gate.provider == "ashby" and re.fullmatch(r"[a-f0-9-]{36}", identifier):
                gate.expected[identifier] = value
            token = uuid4().hex
            self.editors.setdefault(key, {})[token] = (identifier, rows[0]["label"], rows[0]["type"], True)
            await self.edit(key, version, token, "", value)
        fa.remember(state.career, item.job, field, value)
        self.pending[key].pop(field, None)
        return {"question": self.next_question(key, version)}

    async def window(self, page, mode):
        # Chromium window management is optional on some desktop window managers.
        try:
            client = await page.context.new_cdp_session(page)
            try:
                target = await client.send("Browser.getWindowForTarget")
                await client.send("Browser.setWindowBounds", {
                    "windowId": target["windowId"], "bounds": {"windowState": mode}})
            finally:
                await client.detach()
        except Exception:
            pass

    async def show(self, key, version):
        review = self.views.get(key) or self.reviews.get(key)
        if not review or review[0] != version:
            raise HTTPException(409, "No open managed form for this resume. Check the existing window before retrying.")
        _, page, job = review
        try:
            await check_page(page, job)
            await self.window(page, "normal")
            await page.bring_to_front()
        except Exception:
            raise HTTPException(409, "The form changed or closed. Check the existing window.") from None
        return {"shown": True}

    async def take_control(self, state, key, version):
        """Release a reviewed browser to its owner once, without clicking or navigating."""
        async with self.edit_lock:
            review = self.reviews.get(key)
            guard = self.guards.get(key)
            if not review or review[0] != version or not guard or self.views.get(key) != review:
                raise HTTPException(409, "This form is no longer available for handoff.")
            _, page, job = review
            await check_page(page, job)
            if packet(state, key, version).job != job:
                raise HTTPException(409, "The job changed. Review the application again.")
            await self.window(page, "normal")
            await page.bring_to_front()
            watcher = self.watchers.pop(key, None)
            if watcher:
                await watcher.detach()
            await check_page(page, job)
            if self.reviews.get(key) is not review:
                raise HTTPException(409, "The application closed.")
            record(state, key, version, "manual_handoff_requested")
            for mapping in (self.views, self.reviews, self.editors, self.pending, self.guards, self.gates):
                mapping.pop(key, None)
            try:
                await guard.evaluate("release=>release()")
                await page.context.unroute_all(behavior="wait")
            except Exception:
                raise HTTPException(409, "Handoff interrupted. Check the browser before retrying.") from None
            if self.active.get(key):
                self.manual[key] = version
            record(state, key, version, "manual_control")
            return {"manual": True}

    async def start(self, state, key, version, *, embedded=False):
        if key in self.active:
            raise HTTPException(409, "Preparation already open. Review or close its browser window.")
        self.active[key] = None
        browser = gate = None
        try:
            item = packet(state, key, version)
            record(state, key, version, "checking")
            await asyncio.to_thread(verify_live, item.job)
            browser = await self.launch(headless=False)
            self.active[key] = browser
            gate = Gate(item)
            page = await open_page(browser, gate, minimize=self.window if embedded else None)

            async def recheck():
                if packet(state, key, version) != item:
                    raise HTTPException(409, "The approved information changed. Review it again.")


            def release(*_):
                if self.active.get(key) is browser:
                    self.active.pop(key, None)
                    self.guards.pop(key, None)
                    self.gates.pop(key, None)
                    self.watchers.pop(key, None)
                    self.manual.pop(key, None)
                    self.reviews.pop(key, None)
                    self.views.pop(key, None)
                    self.editors.pop(key, None)
                    self.pending.pop(key, None)

            self.views[key] = (version, page, item.job)
            browser.on("disconnected", release)
            page.on("close", lambda *_: asyncio.create_task(browser.close()))
            try:
                fields = await fill(page, gate, recheck)
                known = fa.answers(state, item)
                scoped = choices.approved(state.career, item.job)
                if scoped.get("LinkedIn Profile"):
                    known["linkedin"] = fa.validate("linkedin", scoped["LinkedIn Profile"])
                extra, self.pending[key] = await additional_fields(page, item, known, gate)
                fields.extend(extra)
                if gate.provider == "ashby":
                    async def check():
                        await check_page(page, item.job)
                        await recheck()
                    selected, missing = await choices.fill_choices(page, gate, scoped, check)
                    fields.extend(selected)
                    gate.needs_review.extend(missing)
                await verify_attachment(page, gate)
                await recheck()
            except Exception:
                gate.armed = False
                if not gate.sent or page.is_closed():
                    raise
                record(state, key, version, "transfer_unconfirmed")
                return dict(status="check_attachment", fields=[], uploaded=False, submitted=False)
            try:
                self.watchers[key] = await watch_salary(page, state.career)
                watching = True
            except Exception:
                watching = False
            self.gates[key] = gate
            self.guards[key] = gate.guard
            self.reviews[key] = (version, page, item.job)
            record(state, key, version, "review", fields)
            return dict(status="review", fields=fields, uploaded=True, submitted=False,
                        needs_review=gate.needs_review, salary_memory=watching,
                        question=self.next_question(key, version))
        except BaseException as exc:
            self.active.pop(key, None)
            self.views.pop(key, None)
            self.editors.pop(key, None)
            self.reviews.pop(key, None)
            if browser:
                await browser.close()
            if gate:
                record(state, key, version, "transfer_unconfirmed" if gate.sent else "blocked")
            if isinstance(exc, HTTPException):
                raise
            if not isinstance(exc, Exception):
                raise
            raise HTTPException(409, "Preparation interrupted. Verify the posting and browser installation. "
                                     "A file may have transferred. No application was submitted.") from None
