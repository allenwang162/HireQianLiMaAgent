"""Visible, owner-operated authentication and bounded job navigation. No LLM access."""

import asyncio
import json
import ipaddress
import re
import socket
import time
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, TimeoutError as BrowserTimeout
from backend.job_url import public_url, destination, classify, normalize, LINKEDIN
from backend.job_sources import board_from_link

# A browser condition, evaluated on rendering frames, never an HTML/body dump.
VISIBLE = r"""() => {
 const visible=e=>e && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
 const first=s=>Array.from(document.querySelectorAll(s)).find(visible);
 const text=s=>first(s)?.innerText?.trim()||'';
 const body=document.body?.innerText||'';
 if(first('iframe[title*="challenge" i], [data-captcha], #captcha-internal, .g-recaptcha') ||
    /verify you are human|complete the security check/i.test(body))return {state:'CAPTCHA_REQUIRED'};
 if(first('input[type=password],input[autocomplete=one-time-code],#authwall,.authwall,.contextual-sign-in-modal [role=dialog],.sign-in-modal [role=dialog]') ||
    /sign in to (view|continue|apply)|join linkedin to view/i.test(body) ||
    /sign in|join (?:now|linkedin)|log in/i.test(text('[role=dialog],dialog[open],.modal__overlay,.authwall')) ||
    (/^\/(authwall|login|uas\/login|signup)\b/.test(location.pathname)&&/sign in|join linkedin/i.test(body)))return {state:'LOGIN_REQUIRED'};
 if(/no longer accepting applications|position (?:has been|is) (?:closed|filled)|job (?:has expired|is no longer available)|posting has been removed/i.test(body))return {state:'CLOSED'};
 if(/you (?:have )?already applied|you applied (?:on|to this job)/i.test(body))return {state:'ALREADY_APPLIED'};
 let title=text('[data-automation-id=jobPostingHeader]')||text('.job-details-jobs-unified-top-card__job-title,h1,.top-card-layout__title,[data-job-title]');
 let company=text('[data-company],.job-details-jobs-unified-top-card__company-name,.topcard__org-name-link,[data-automation-id=companyName],.company-name') ||
    first('[data-automation-id=headerLogo] img,img[data-automation-id=headerLogo]')?.alt||'';
 let description=text('[data-automation-id=jobPostingDescription],#job-details,.jobs-description__content,.show-more-less-html__markup,[data-description],.job-description,.job__description');
 let req=text('[data-requisition],[data-automation-id=jobPostingJobId],[data-automation-id=jobRequisitionId],[data-automation-id=requisitionId]')||
   body.match(/(?:requisition (?:id|number)|job id)\s*[:#]?\s*([A-Z0-9_-]{4,40})\b/i)?.[1]||'';
 let scope=document;
 if(['www.linkedin.com','linkedin.com','m.linkedin.com'].includes(location.hostname)){
   const main=first('main');
   const about=main&&Array.from(main.querySelectorAll('h2')).find(e=>visible(e)&&/^About the job$/i.test(e.innerText.trim()));
   if(about){
     scope=main;
     // Signed-in layout renders the role in a paragraph. Require both
     // public title segments to agree with visible elements in this job.
     const parts=document.title.replace(/^\(\d+\)\s*/,'').split(' | ');
     if(parts.length===3&&parts[2]==='LinkedIn'){
       const before=(e,t)=>visible(e)&&e.innerText.trim()===t&&(e.compareDocumentPosition(about)&4);
       const role=Array.from(main.querySelectorAll('p,h1')).find(e=>before(e,parts[0]));
       const org=Array.from(main.querySelectorAll('a[href*="/company/"]')).find(e=>before(e,parts[1]));
       if(role&&org){title=role.innerText.trim();company=org.innerText.trim()}
     }
     for(let section=about.parentElement;!description&&section&&section!==main;section=section.parentElement){
       const content=section.innerText.trim().replace(/^About the job\s*/i,'');
       if(content.length>=30&&section.innerText.trim().startsWith(about.innerText))description=content;
     }
   }
 }
 if(location.hostname==='www.careers.peraton.com'){
   scope=first('.section.job-description');
   if(!scope||!title||document.title.toLowerCase()!==('Careers at Peraton | '+title).toLowerCase())return false;
   const blocks=Array.from(document.querySelectorAll('.rte.w-richtext')).filter(visible);
   if(blocks.length<2)return false;
   company='Peraton';
   title=document.title.slice('Careers at Peraton | '.length);
   req=scope.innerText.match(/^\d{4}-\d+$/m)?.[0]||'';
   if(!req)return false;
   description=blocks.map(e=>e.innerText.trim()).join('\n\n');
 }
 const workday=location.hostname.endsWith('.myworkdayjobs.com');
 let options=[];
 if(workday){
   title=text('[data-automation-id=jobPostingHeader]')||text('[data-job-title],main h2,[itemprop=title]')||title;
   description=description||text('[itemprop=description],[data-automation-id=jobDescription]');
   const norm=x=>String(x||'').toLowerCase().replace(/&/g,' and ').replace(/[^a-z0-9]+/g,' ').trim();
   const key=x=>norm(x).replace(/^(?:[0-9]+ )?(?:the )?/,'').replace(/ (?:inc|llc|corporation|corp|limited|ltd)$/,'').trim();
   const content=' '+norm(description)+' ';
   const corroborates=x=>key(x).length>=3 && content.includes(' '+key(x)+' ');
   const names=[];
   for(const script of document.querySelectorAll('script[type="application/ld+json"]')){
     let root;
     try {root=JSON.parse(script.textContent)} catch {continue}
     for(const data of [root].flatMap(x=>x?.['@graph']||x)){
       if(!data||!title||norm(data.title)!==norm(title))continue;
       const name=data.hiringOrganization?.name;
       if(typeof name!=='string'||!name.trim()||name.length>180)continue;
       const id=data.identifier?.value;
       if(id && req && norm(id)!==norm(req.split(/\s+/).pop()))return {state:'IDENTITY_MISMATCH'};
       names.push(name.trim().replace(/^\d+\s+(?:The\s+)?/i,''));
     }
   }
   const brand=decodeURIComponent(location.pathname.split('/').find(x=>/careers?(_site)?$/i.test(x))||'')
      .replace(/[_-]careers?(_site)?$/i,'').replace(/_/g,' ');
   // Site slugs omit punctuation. Keep the spelling from visible employer copy.
   const words=norm(brand).split(' ');
   const publicCopy=description+' '+text('[data-automation-id=jobSidebar]')+' '+text('[data-automation-id=headerTitle]');
   const visibleBrand=words.length>=2 && words.length<=10 && words.every(w=>w.length>=2) ?
     publicCopy.match(new RegExp('\\b'+words.join('(?:[ ,.-]+(?:&|and)\\s+|[ ,.-]+)')+'\\b','i'))?.[0]:'';
   const explicit=text('[data-company],[data-automation-id=companyName],[itemprop=hiringOrganization]');
   if(!explicit && /^(?:logo|search for jobs|company logo)$/i.test(company.trim()))company='';
   const choices=[...new Set([...names,explicit,company,brand].filter(Boolean))];
   for(const name of choices){
     const match=names.some(n=>key(n)===key(name));
     const site=key(brand)===key(name)&&key(name).length>=4;
     if((match||site)&&corroborates(name))options.push(name);
     else if(match&&explicit&&key(explicit)===key(name))options.push(name);
     else if(match&&key(name).split(' ').length>=3&&
       norm(description).split(' ').includes(key(name).split(' ')[0])&&
       key(name).split(' ')[0]===location.hostname.split('.')[0])options.push(name);
   }
   if(names.length&&explicit&&!names.some(n=>key(n)===key(explicit)))return {state:'IDENTITY_MISMATCH'};
   if(visibleBrand && !explicit && !options.length)options.push(visibleBrand);
   if(options.length)company=options[0];
   else if(names.length||!explicit)company='';
   if(new Set(options.map(key)).size>1)company='';
 }
 const controls=Array.from(scope.querySelectorAll('a,button,[role=button]')).filter(e=>visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&/^(?:apply(?: now| for this job| for this position)?|easy apply)$/i.test(e.innerText.trim()));
 const apply=controls[0];
 if(workday&&title&&req&&description.length>=30&&apply&&!company)
   return {state:'EMPLOYER_UNVERIFIED',title,options,req,description,location:text('[data-location],[data-automation-id=locations]'),
     pay:text('[data-salary],[data-automation-id=compensation]'),label:apply.innerText.trim(),href:apply.getAttribute('href')||''};
 if((workday&&!req)||!company||!title||!description||!apply||description.length<30)return false;
 return {state:'POSTING',title,company,description,req,location:text('[data-location],[data-automation-id=locations]'),
 pay:text('[data-salary],[data-automation-id=compensation]'),label:apply.innerText.trim(),href:apply.getAttribute('href')||''};
}"""


class Stop(Exception):
    def __init__(self, status):
        self.status = status


def same(a, b):
    return re.sub(r"\W+", "", a.casefold()) == re.sub(r"\W+", "", b.casefold())


def verify(previous, visible, url):
    company, title = visible["company"].strip(), visible["title"].strip()
    req = visible["req"].strip()
    if req:
        req = req.split()[-1].strip("#:")
    if (
        not company
        or not title
        or len(company) > 180
        or len(title) > 250
        or len(req) > 80
    ):
        raise Stop("IDENTITY_MISMATCH")
    if previous and (
        not same(previous["company"], company)
        or not same(previous["title"], title)
        or (previous["req"] and previous["req"].casefold() != req.casefold())
    ):
        raise Stop("IDENTITY_MISMATCH")
    if classify(url) == "workday":
        match = re.search(r"/job/.+_([\w-]+)/?$", urlsplit(url).path)
        if not match or not req or req.casefold() != match[1].casefold():
            raise Stop("IDENTITY_MISMATCH")
    return dict(company=company, title=title, req=req or previous.get("req", ""))


async def public_host(host):
    addresses = await asyncio.wait_for(
        asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM),
        timeout=4,
    )
    return bool(addresses) and all(
        ipaddress.ip_address(r[4][0]).is_global for r in addresses
    )


class JobBrowser:
    def __init__(self, root):
        self.root = root / "browser_profiles" / "job-resolution"
        self.driver = self.context = None
        self.pages = {}
        self.tab_choices = {}
        self.human = set()
        self.owner_tabs = {}
        self.login_pages = {}
        self.registration = {}
        self.blocked_auth = set()
        self.write_blocks = {}
        self.drafts = {}
        self.registration_status = {}
        self.activity = None
        self.timeout = 12000
        self.upload = None
        self.interpret = None

    async def close(self):
        if self.context:
            await self.context.close()
        if self.driver:
            await self.driver.stop()

    def give_control(self, thread, page, posting):
        """Only an explicit handoff grants native Workday traffic on this tab."""
        origin = urlsplit(posting)
        if (self.pages.get(thread) is not page or page.is_closed() or self.upload
                or origin.scheme != "https" or not origin.hostname.endswith(".myworkdayjobs.com")
                or urlsplit(page.url)[:2] != origin[:2]):
            return False
        self.human.add(page)
        self.owner_tabs[page] = (thread, origin[:2])
        return True

    def resume_control(self, thread):
        for page, (owner, _) in list(self.owner_tabs.items()):
            if owner == thread:
                self.owner_tabs.pop(page, None)
                self.human.discard(page)
                self.end_registration(page)

    def workday_session(self, page, dest):
        """Normal first-party traffic for the pinned Workday tab in either mode."""
        lease = self.owner_tabs.get(page)
        if lease and page in self.human:
            thread, origin = lease
        else:
            draft = self.drafts.get(page)
            if not draft:
                return False
            thread, origin = draft.thread, draft.source[:2]
            from backend.workday_control import application_scope
            scope = application_scope(draft.source.path)
            if not scope or scope != application_scope(urlsplit(page.url).path):
                return False
        return (self.pages.get(thread) is page and origin[0] == "https"
                and dest.hostname.endswith(".myworkdayjobs.com")
                and urlsplit(page.url)[:2] == origin == dest[:2])

    def end_registration(self, page):
        self.registration.pop(page, None)
        self.blocked_auth.discard(page)
        self.registration_status.pop(page, None)

    async def owner_login(self, page, ats_url):
        verified = public_url(ats_url)
        if (page not in self.human or not verified.hostname.endswith(".myworkdayjobs.com")
                or urlsplit(page.url)[:2] != verified[:2]):
            return False
        # Keep the gesture in a document-local closure. Never inspect input values.
        handle = await page.evaluate_handle("""() => {
          let until = 0, clicked = false;
          document.addEventListener('click', e => {
            const button = e.target.closest?.('[data-automation-id=createAccountSubmitButton],button,[role=button]');
            if (!e.isTrusted || !button?.getClientRects().length) return;
            const specific = button.matches('[data-automation-id=createAccountSubmitButton]');
            const passwords = [...document.querySelectorAll('input[type=password]')].filter(
              el=>el.getClientRects().length && getComputedStyle(el).visibility==='visible'
            );
            if (passwords.length && (specific ||
                (passwords.length >= 2 && /^create account$/i.test(button.innerText.trim())))) {
              clicked = true;
              until = performance.now()+8000;
            }
          }, true);
          return consume => {
            if (!consume) return clicked && performance.now()>=until;
            const ok = performance.now()<until;
            until=0;
            return ok;
          };
        }""")
        self.blocked_auth.discard(page)
        self.registration_status.pop(page, None)
        self.registration[page] = (verified, handle)
        page.once("close", lambda *_: self.end_registration(page))
        return True

    def registration_event(self, page, result):
        self.registration_status[page] = result
        if self.activity:
            thread = next((key for key, value in self.pages.items() if value is page), None)
            self.activity.record("browser", "registration", result, thread,
                                 level="info" if result == "allowed" else "warning")

    async def login_signal(self, page):
        active = self.registration.get(page)
        if not active:
            return ""
        if page in self.registration_status:
            return self.registration_status[page]
        try:
            if await active[1].evaluate("check => check(false)"):
                return "no_request"
        except Exception:
            return "document_changed"
        return "other" if page in self.blocked_auth else ""

    async def registration_allowed(self, page, r, u):
        active = self.registration.get(page)
        if not active or page not in self.human or r.method != "POST":
            return False
        verified, handle = active
        registration = bool(re.search(r"/(?:register|registration|createAccount)/?$", u.path, re.I))
        def denied(reason):
            if registration and self.registration.get(page) is active:
                self.registration_event(page, reason)
            return False
        if u[:2] != verified[:2]:
            return denied("destination")
        if urlsplit(page.url)[:2] != verified[:2]:
            return denied("page_origin")
        if r.frame != page.main_frame:
            return denied("frame")
        if r.redirected_from:
            return denied("redirect")
        if u.query:
            return denied("query")
        tenant = re.escape(verified.hostname.partition(".")[0])
        site = re.match(r"/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)/job/", verified.path)
        if not site:
            return denied("site")
        # Workday's candidate client posts an encoded form relative to the
        # locale and career site. Never inspect the form body or session token.
        career_site = re.escape(site[1])
        # An empty locale can leave a second slash after the verified origin.
        if re.fullmatch(rf"/(?:(?:[a-z]{{2}}-[A-Z]{{2}})?/)?{career_site}/register", u.path):
            media_type = r.headers.get("content-type", "").partition(";")[0].strip().lower()
            if media_type != "application/x-www-form-urlencoded" or r.resource_type not in {"xhr", "fetch"}:
                return denied("format")
        elif not re.fullmatch(
            rf"/wday/cxs/{tenant}/{re.escape(site[1])}/(?:register|registration|createAccount|account/create|candidateAccount|account)/?",
            u.path, re.I,
        ):
            return denied("site")
        try:
            clicked = await handle.evaluate("consume => consume(true)")
        except Exception:
            return denied("document_changed")
        if not clicked or self.registration.get(page) is not active or page not in self.human:
            return denied("gesture")
        self.registration_event(page, "allowed")
        return True

    async def route(self, route):
        r = route.request
        try:
            u = public_url(r.url)
            if not await public_host(u.hostname):
                return await route.abort()
            if re.search(r"/(?:submit(?:application)?|finalize)(?:/|$)", u.path, re.I):
                return await route.abort()
            if r.method in ("GET", "HEAD", "OPTIONS"):
                return await route.continue_()
            page = r.frame.page
            if self.workday_session(page, u):
                # Never parse normal application traffic. Only gate an agent file
                # transfer while it is active and keep the final-action backstop.
                if re.search(r"submit|finalize|finishapplication", u.path, re.I):
                    return await route.abort()
                if self.upload and r.headers.get("content-type","").startswith("multipart/form-data"):
                    if not self.upload.permits(page, r):
                        return await route.abort()
                return await route.continue_()
            if page in self.registration and r.method == "POST":
                if await self.registration_allowed(page, r, u):
                    return await route.continue_()
            # Human login traffic only on recognized auth pages, never arbitrary job mutations.
            if (
                page in self.human
                and r.method == "POST"
                and u.hostname == urlsplit(page.url).hostname
                and (
                    u.hostname in LINKEDIN or u.hostname.endswith(".myworkdayjobs.com")
                )
                and not re.search(r"register|registration|account", u.path, re.I)
                and re.search(
                    r"/(?:login|checkpoint|uas|auth|challenge|captcha|signin|authenticate)(?:/|$)",
                    u.path,
                    re.I,
                )
            ):
                return await route.continue_()
            login = self.login_pages.get(page)
            if (
                page in self.human
                and login
                and r.method == "POST"
                and u.hostname == "careers-peraton.icims.com"
                and r.url == page.url == login
                and u.path.endswith("/job/login")
                and not u.query
                and r.is_navigation_request()
                and r.frame == page.main_frame
                and r.headers.get("content-type", "").startswith(
                    "application/x-www-form-urlencoded"
                )
            ):
                return await route.continue_()
            draft = self.drafts.get(page)
            if draft and self.pages.get(draft.thread) is page and draft.permits(page, r):
                return await route.continue_()
            if self.upload and self.upload.permits(page, r):
                return await route.continue_()
            if u.hostname.endswith(".myworkdayjobs.com") and u.hostname == urlsplit(page.url).hostname:
                thread = next((key for key, value in self.pages.items() if value is page), None)
                if thread and "/apply" in urlsplit(page.url).path:
                    path = u.path.lower()
                    reason = ("ATTACHMENT" if "scanfile" in path or "upload" in path else
                              "LOOKUP" if "/values/" in path else
                              "DRAFT" if "/jobapplication/" in path or "/applications" in path else "OTHER")
                    if reason in {"ATTACHMENT", "DRAFT"}:
                        self.write_blocks[thread] = reason
                    if self.activity:
                        self.activity.record("browser", "WORKDAY_WRITE", reason, thread, level="warning")
                        if reason in {"ATTACHMENT", "DRAFT"}:
                            # Only fixed operation names. Never record IDs, query or request data.
                            if reason == "DRAFT":
                                detail = getattr(draft, "reason", None) or "DRAFT_UNBOUND"
                                self.activity.record("browser", "WORKDAY_WRITE", detail, thread, level="warning")
                            leaf = path.rstrip("/").rsplit("/", 1)[-1]
                            if leaf not in {"scanfile", "attachments", "resume", "contactinformation",
                                            "parse", "upload", "save", "validate", "jobapplication"}:
                                leaf = "unknown"
                            method = r.method if r.method in {"PATCH","PUT","POST","DELETE"} else "OTHER"
                            self.activity.record("browser", "BLOCKED_" + method, leaf, thread, level="warning")
            if page in self.registration and r.method == "POST" and u.hostname == urlsplit(page.url).hostname:
                self.blocked_auth.add(page)
        except Exception:
            pass
        await route.abort()

    async def launch(self):
        if self.context:
            return self.context
        if self.root.is_symlink() or self.root.parent.is_symlink():
            raise Stop("BROWSER_UNAVAILABLE")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root.chmod(0o700)
        if not self.driver:
            self.driver = await async_playwright().start()
        for channel in ("msedge", None):
            try:
                self.context = await self.driver.chromium.launch_persistent_context(
                    str(self.root),
                    channel=channel,
                    headless=False,
                    accept_downloads=False,
                    service_workers="block",
                    timeout=12000,
                )
                break
            except Exception:
                if channel is None:
                    raise Stop("BROWSER_UNAVAILABLE") from None
        self.context.on("close", lambda *_: setattr(self, "context", None))
        await self.context.route("**/*", self.route)
        await self.context.route_web_socket("**/*", lambda ws: ws.close())
        await self.context.add_init_script("""document.addEventListener('keydown',e=>{
          if(e.key==='Enter' && !e.target.matches('textarea,[contenteditable=true]') && !document.querySelector('input[type=password]')){
            e.preventDefault();e.stopImmediatePropagation();
          }
        },true);
        document.addEventListener('submit',e=>{
          const login=location.hostname==='careers-peraton.icims.com'&&location.pathname.endsWith('/job/login')&&
            e.isTrusted&&e.submitter&&/^(continue|next|sign in|log in)$/i.test((e.submitter.innerText||e.submitter.value||'').trim())&&
            e.target.action===location.href&&e.target.method==='post'&&e.target.querySelector('input[type=email]');
          if(!login&&!e.target.querySelector('input[type=password],input[autocomplete=one-time-code]')){
           e.preventDefault();e.stopImmediatePropagation();
          }
        },true);""")
        return self.context

    async def acquire(self, thread, url):
        context = await self.launch()
        page = self.pages.get(thread)
        if not page or page.is_closed():
            page = next(
                (
                    p
                    for p in context.pages
                    if p.url == url and p not in self.pages.values()
                ),
                None,
            )
            if not page:
                page = await context.new_page()
            self.pages[thread] = page
        self.resume_control(thread)
        self.end_registration(page)
        self.human.discard(page)
        self.login_pages.pop(page, None)
        await page.bring_to_front()
        return page

    async def action(self, page, label):
        # Only a visible, non-submit navigation control, never a generic CSS click.
        button = page.get_by_text(label, exact=True).filter(visible=True)
        if await button.count() != 1 or not await button.evaluate("""e=>{
          const b=e.closest('button,a,[role=button]');
          return !!b && !b.closest('form') && !b.disabled && !b.matches('[type=submit],[form],[formaction]');
        }"""):
            raise Stop("IDENTITY_MISMATCH")
        return await self.follow(
            page,
            button,
            "()=>{const x=("
            + VISIBLE
            + ")();return location.href!=="
            + json.dumps(page.url)
            + "||x&&x.state!=='POSTING'}",
        )

    async def follow(self, page, button, condition):
        # Apply can open a popup, navigate in place or display a modal.
        previous_url = page.url
        popup = asyncio.create_task(page.wait_for_event("popup", timeout=self.timeout))
        rendered = asyncio.create_task(
            page.wait_for_function(condition, timeout=self.timeout)
        )
        try:
            await button.click(timeout=self.timeout)
            done, _ = await asyncio.wait(
                [popup, rendered], return_when=asyncio.FIRST_COMPLETED
            )
            if popup in done:
                target = popup.result()
                await target.wait_for_url(
                    lambda url: url.startswith("https://"),
                    timeout=self.timeout,
                    wait_until="domcontentloaded",
                )
            else:
                rendered.result()
                target = page
            public_url(target.url)
            if self.activity and (target is not page or target.url != previous_url):
                thread = next((k for k, v in self.pages.items() if v is page), None)
                self.activity.record("browser", "TAB_SELECTION",
                                     "TAB_POPUP" if target is not page else "TAB_REDIRECT", thread)
            return target
        finally:
            for task in (popup, rendered):
                if not task.done():
                    task.cancel()
            await asyncio.gather(popup, rendered, return_exceptions=True)

    async def resolve(self, state, trace):
        thread = state["thread"]
        url = state["canonical_url"]
        page = await self.acquire(thread, url)
        # A source board can omit the ATS requisition. Revalidate each hop
        # against its own prior evidence, never infer an ID from another page.
        identity = {}
        observed = state.setdefault("observed", {})
        visited = set()
        for hop in range(6):
            start = time.monotonic()
            try:
                if hop == 0 or page.url != url:
                    await page.goto(
                        url, wait_until="domcontentloaded", timeout=self.timeout
                    )
                data = await (
                    await page.wait_for_function(VISIBLE, timeout=self.timeout)
                ).json_value()
                actual = public_url(page.url)
                if data["state"] == "EMPLOYER_UNVERIFIED":
                    state["ai_available"] = bool(data["options"])
                if data["state"] == "EMPLOYER_UNVERIFIED" and self.interpret and data["options"]:
                    name = await self.interpret(data)
                    if name in data["options"]:
                        data.update(state="POSTING", company=name)
                trace(page.url, await page.title(), data["state"], start)
                if data["state"] != "POSTING":
                    if data["state"] in ("LOGIN_REQUIRED", "CAPTCHA_REQUIRED"):
                        self.human.add(page)
                    raise Stop(data["state"])
                if classify(url) == "workday" and normalize(page.url) != normalize(url):
                    raise Stop("IDENTITY_MISMATCH")
                if classify(url) == "linkedin" and normalize(page.url) != url:
                    raise Stop("IDENTITY_MISMATCH")
                kind = classify(page.url, data["label"].casefold() == "easy apply")
                hop_key = normalize(page.url)
                if hop_key in observed:
                    verify(observed[hop_key], data, page.url)
                identity = verify(identity, data, page.url)
                observed[hop_key] = identity
                visited.add(hop_key)
                state["identity"] = identity
                # The iCIMS link goes directly to account access. Keep the verified
                # employer description for tailoring without opening an application.
                if actual.hostname == "www.careers.peraton.com":
                    apply_url = destination(page.url, data["href"])
                    target = public_url(apply_url)
                    match = re.fullmatch(
                        r"/jobs/([0-9]+)/[^/]+/job/login/?", target.path
                    )
                    if (
                        target.hostname != "careers-peraton.icims.com"
                        or not match
                        or not identity["req"].endswith("-" + match[1])
                    ):
                        raise Stop("IDENTITY_MISMATCH")
                    return dict(
                        **identity,
                        url=normalize(page.url),
                        description=data["description"],
                        location=data["location"],
                        pay=data["pay"],
                        verified=True,
                        ats="icims",
                        board="icims:peraton",
                        id=match[1],
                        application_link=normalize(apply_url),
                    )
                if kind not in ("linkedin", "generic") or (
                    kind == "generic"
                    and not data["href"]
                    and hop > 0
                    and data["req"]
                    and await page.locator("input[type=file]").count()
                ):
                    clean = normalize(page.url)
                    board = board_from_link(clean)
                    return dict(
                        **identity,
                        url=clean,
                        description=data["description"],
                        location=data["location"],
                        pay=data["pay"],
                        verified=True,
                        ats=kind,
                        board=board[0] if board else kind + ":" + actual.hostname,
                        id=board[1] if board else identity["req"] or clean,
                    )
                if data["href"]:
                    url = destination(page.url, data["href"])
                    if url == page.url or normalize(url) in visited:
                        raise Stop("IDENTITY_MISMATCH")
                else:
                    page = await self.action(page, data["label"])
                    self.pages[thread] = page
                    url = page.url
            except (BrowserTimeout, TimeoutError):
                trace(url, "", "TIMEOUT", start)
                raise Stop("TIMEOUT") from None
        raise Stop("IDENTITY_MISMATCH")
