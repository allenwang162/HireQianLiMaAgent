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
 if(location.hostname==='huntington.wd12.myworkdayjobs.com' && !company &&
    /\bHuntington\b/i.test(description) && first('[data-automation-id=requisitionId]')){
   for(const script of document.querySelectorAll('script[type="application/ld+json"]')){
     let data;
     try {data=JSON.parse(script.textContent)} catch {continue}
     if(data.title?.trim()===title && /^(?:\d+ )?(?:The )?Huntington National Bank$/i.test(data.hiringOrganization?.name||'')){
       company='Huntington National Bank';
     }
   }
 }
 const controls=Array.from(scope.querySelectorAll('a,button,[role=button]')).filter(e=>visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&/^(?:apply(?: now| for this job| for this position)?|easy apply)$/i.test(e.innerText.trim()));
 const apply=controls[0];
 if((location.hostname.endsWith(".myworkdayjobs.com")&&!req)||!company||!title||!description||!apply||description.length<30)return false;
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
        self.human = set()
        self.login_pages = {}
        self.timeout = 12000
        self.upload = None

    async def close(self):
        if self.context:
            await self.context.close()
        if self.driver:
            await self.driver.stop()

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
            # Human login traffic only on recognized auth pages, never arbitrary job mutations.
            if (
                page in self.human
                and r.method == "POST"
                and u.hostname == urlsplit(page.url).hostname
                and (
                    u.hostname in LINKEDIN or u.hostname.endswith(".myworkdayjobs.com")
                )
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
            if self.upload and self.upload.permits(page, r):
                return await route.continue_()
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
          if(e.key==='Enter' && !document.querySelector('input[type=password]')){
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
