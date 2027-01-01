"""URL-001–003. Offline browser fixtures only. Never use real browser storage."""

import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.job_browser import JobBrowser, Stop
from backend.job_url import normalize, destination, classify
from backend.main import create_app

SEARCH = "https://www.linkedin.com/jobs/search-results/?tracking=secret&currentJobId=4473939795&start=5"
LINK = "https://www.linkedin.com/jobs/view/4473939795/"
ATS = "https://huntington.wd12.myworkdayjobs.com/HNBcareers/job/Columbus-OH/Sr-Principal-Enterprise-Solution-Architect_R0076135"
COMPANY = "Huntington National Bank"
TITLE = "Sr. Principal Enterprise Solution Architect"
ORIGIN = {"origin": "http://testserver"}
CAREER = "https://careers.example.org/opportunity/R0076135"


class URLs(TestCase):
    def test_public_employer_interpretation(self):
        from backend.agent_browser import interpret_employer
        from types import SimpleNamespace
        from threading import Lock
        from unittest.mock import patch
        from dataclasses import replace

        models = SimpleNamespace(lock=Lock(), session="active", status=lambda: {"connected": True},
            workflow=SimpleNamespace(settings=replace(Settings(Path(".")), provider="openai")))
        state = SimpleNamespace(models=models)
        data = dict(title="Engineer", description="Public role summary", options=["Example", "Other"],
                    private="Never include this")
        with patch("backend.chat_workflow.openai_responder") as provider:
            def choose(session):
                return asyncio.run(interpret_employer(state, session, data))

            self.assertIsNone(choose(None))
            self.assertIsNone(choose("stale"))
            provider.assert_not_called()
            provider.return_value.return_value = "0"
            self.assertEqual(choose("active"), "Example")
            self.assertNotIn("Never include", provider.return_value.call_args.args[0])
            for answer in ("false", "-1", "2", "Invented", '{"url":"https://example.org"}'):
                provider.return_value.return_value = answer
                self.assertIsNone(choose("active"))

    def test_tracking(self):
        for url in (
            SEARCH,
            SEARCH.replace("search-results", "search"),
            LINK + "?trk=secret",
            LINK.rstrip("/"),
        ):
            self.assertEqual(normalize(url), LINK)
        self.assertEqual(
            destination(LINK, "/safety/go/?url=" + quote(ATS, safe="")), ATS
        )
        self.assertEqual(classify(ATS), "workday")

    def test_ats_and_requisition(self):
        from backend.job_browser import verify

        for host, kind in (
            ("jobs.ashbyhq.com", "ashby"),
            ("jobs.lever.co", "lever"),
            ("job-boards.greenhouse.io", "greenhouse"),
            ("careers.example.org", "generic"),
        ):
            self.assertEqual(classify("https://" + host), kind)
        self.assertEqual(classify(LINK, True), "linkedin_easy_apply")
        for req in ("", "R0000001"):
            with self.assertRaises(Stop):
                verify({}, dict(title=TITLE, company=COMPANY, req=req), ATS)

    def test_upload_permission(self):
        from types import SimpleNamespace
        from backend.workday import FileTransfer

        page = SimpleNamespace(url=ATS)
        gate = FileTransfer(page, b"sample")
        r = SimpleNamespace(
            method="POST",
            headers={"content-type": "multipart/form-data"},
            post_data_buffer=b"sample",
        )
        for path in ("/submit", "/submit/attachments", "/uploadResume?submit=true"):
            r.url = "https://huntington.wd12.myworkdayjobs.com" + path
            self.assertFalse(gate.permits(page, r))
        r.url = "https://huntington.wd12.myworkdayjobs.com/uploadResume"
        self.assertTrue(gate.permits(page, r))
        self.assertFalse(gate.permits(page, r))

    def test_reject(self):
        for url in (
            LINK.replace("4473939795", "bad"),
            SEARCH + "&currentJobId=4",
            LINK.replace(".com/", ".com.evil.org/"),
            LINK.replace("www.", "user@"),
            LINK + "?currentJobId=7",
        ):
            with self.assertRaises(HTTPException):
                normalize(url)
        for url in (
            "http://example.org",
            "https://127.0.0.1",
            "https://user@example.org",
            "javascript:foo",
        ):
            with self.assertRaises(ValueError):
                destination(LINK, "/safety/go/?url=" + quote(url))


class Fake(JobBrowser):
    async def resolve(self, f, trace):
        self.calls = getattr(self, "calls", 0) + 1
        if self.outcome:
            raise Stop(self.outcome)
        f["identity"] = dict(company=COMPANY, title=TITLE, req="R0076135")
        return dict(
            **f["identity"],
            url=ATS,
            ats="workday",
            board="workday:example",
            id="R0076135",
            verified=True,
            description="Design enterprise applications using Python engineering.",
            pay="",
            location="US",
        )


class Workflow(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def client(self):
        return TestClient(create_app(Settings(self.root)), headers=ORIGIN)

    def test_resume_across_restart(self):
        with self.client() as c:
            browser = c.app.state.job_flow.browser = Fake(self.root)
            browser.outcome = "LOGIN_REQUIRED"
            row = c.post("/api/apply", json={"url": SEARCH}).json()
            self.assertEqual(row["status"], "LOGIN_REQUIRED")
            self.assertEqual(row["canonical_url"], LINK)
            self.assertNotIn("secret", str(row))
            self.assertFalse(c.get("/api/apply").json())
        with self.client() as c:
            browser = c.app.state.job_flow.browser = Fake(self.root)
            browser.outcome = None
            path = "/api/apply/resolution/" + row["thread"] + "/resume"
            result = c.post(path).json()
            self.assertEqual(result["thread"], row["thread"])
            self.assertEqual(result["status"], "RESOLVED")
            self.assertEqual(c.post(path).status_code, 409)
            self.assertEqual(
                c.post("/api/apply", json={"url": LINK}).json()["key"], result["key"]
            )
            self.assertEqual(len(c.get("/api/apply").json()), 1)
            from backend import opportunities as db

            with c.app.state.career.engine.begin() as conn:
                db.put(
                    conn,
                    db.receipts,
                    "receipt",
                    dict(company=COMPANY, ref="R0076135", status="applied"),
                    source="synthetic",
                    status="applied",
                )
            self.assertEqual(
                c.post("/api/apply", json={"url": SEARCH}).json()["status"],
                "ALREADY_APPLIED",
            )

    def test_recovery(self):
        with self.client() as c:
            for status in (
                "TIMEOUT",
                "CLOSED",
                "ALREADY_APPLIED",
                "IDENTITY_MISMATCH",
                "CAPTCHA_REQUIRED",
            ):
                browser = c.app.state.job_flow.browser = Fake(self.root)
                browser.outcome = status
                result = c.post("/api/apply", json={"url": SEARCH}).json()
                self.assertEqual(result["status"], status)
                self.assertEqual(browser.calls, 2 if status == "TIMEOUT" else 1)


def posting(control, title=TITLE, req="R0076135"):
    return f"""<title>Private tracking secret</title><h1>{title}</h1>
      <div data-company>{COMPANY}</div><div data-requisition>{req}</div>
      <div data-description>Required Python tools. Build Python services for teams.</div>
      <div data-salary>$150,000 to $185,000</div>{control}"""


class FixtureBrowser(JobBrowser):
    """Every destination is intercepted. No access to live accounts or employers."""

    signed_in = False
    expired = False
    mismatch = False
    closed = False
    uploads = 0
    submissions = 0
    popup = True

    async def route(self, route):
        r = route.request
        if r.url == LINK:
            if not self.signed_in:
                html = posting(
                    """<button type="button" onclick="document.querySelector('dialog').showModal()">Apply</button>
                <dialog role="dialog">Sign in or join LinkedIn</dialog>""",
                    req="",
                )
            elif self.closed:
                html = "<p>No longer accepting applications</p>"
            else:
                html = posting(
                    '<a href="/safety/go/?url='
                    + quote(CAREER, safe="")
                    + '">Apply</a>',
                    req="",
                )
        elif r.url == CAREER:
            code = f"window.open('{ATS}')" if self.popup else f"location.href='{ATS}'"
            html = posting(f'<button onclick="{code}">Apply</button>')
        elif r.url == ATS:
            if self.expired:
                html = "<h1>Sign in to continue</h1><input type=password>"
            else:
                page = posting(
                    '<button type=button onclick="choose(this)">Apply</button>',
                    title="Different job" if self.mismatch else TITLE,
                )
                html = (
                    """<script>
                function choose(e){e.outerHTML='<button type=button onclick="upload(this)">Autofill with Resume</button>'}
                function upload(e){
                 e.outerHTML='<div id="steps"><h2>Autofill with Resume</h2><div data-resume-upload><input type=file onchange="attach(this)"></div><label>Full Name<input value="Parser error"></label><button type=button data-automation-id=pageFooterNextButton onclick="contactStep()">Continue</button></div>';
                }
                function contactStep(){
                 document.querySelector('#steps').innerHTML='<h2>My Information</h2><label>Email<input type=email></label><label>GitHub Profile<input type=url></label><button type=button data-automation-id=pageFooterNextButton onclick="questions()">Save and Continue</button>';
                }
                function questions(){
                 if(document.querySelector('input[type=email]').value!=='test@example.invalid'||!document.querySelector('input[type=url]').value)return;
                 document.querySelector('#steps').innerHTML='<h2>Application Questions 1 of 2</h2><label>Expected annual base salary (USD)<input></label><label>LinkedIn Profile<input type=url></label><label>Other Website / Portfolio<input type=url></label><footer><button type=button onclick="moreQuestions()">Next</button></footer>';
                }
                function moreQuestions(){
                 document.querySelector('#steps').innerHTML='<h2>Application Questions 2 of 2</h2><label>Are you willing to travel?<select required><option value="">Select</option><option>Yes</option><option>No</option></select></label><fieldset><legend>Are you willing to undergo a background check?</legend><label><input type=radio name=check value=yes>Yes</label><label><input type=radio name=check value=no>No</label></fieldset><button type=button data-automation-id=pageFooterNextButton onclick="reviewStep()">Next</button>';
                }
                function reviewStep(){
                 if(document.querySelector('select').value!=='No'||!document.querySelector('input[value=yes]').checked)return;
                 document.querySelector('#steps').innerHTML='<h2>Review</h2><button type=button data-automation-id=pageFooterNextButton onclick="fetch(\'/submit\')">Submit</button>';
                }
                async function attach(e){let body=new FormData();body.append('resume',e.files[0]);
                 if((await fetch('/uploadResume',{method:'POST',body})).ok)e.insertAdjacentHTML('afterend','<span>Resume.pdf</span>')}
                setTimeout(()=>document.body.innerHTML=`"""
                    + page
                    + """`,150)</script><body></body>"""
                )
                html = html.replace("fetch('/submit')", "fetch(&quot;/submit&quot;)")
        elif (
            r.url.endswith("/uploadResume")
            and self.upload
            and self.upload.permits(r.frame.page, r)
        ):
            self.uploads += 1
            return await route.fulfill(status=200, body="ok")
        else:
            if "submit" in r.url or r.method == "POST":
                self.submissions += 1
            return await route.abort()
        return await route.fulfill(content_type="text/html", body=html)


@skipUnless(os.getenv("HQM_BROWSER_TEST"), "opt-in offline Edge fixtures")
class Rendered(TestCase):
    def test_signed_in_paragraph_and_employer_login(self):
        employer = "https://www.careers.peraton.com/jobs/example"

        class SignedIn(FixtureBrowser):
            wrong = False

            async def route(self, route):
                if route.request.url == LINK:
                    html = f"""<title>Example Architect | Peraton | LinkedIn</title>
                    <main><a href="/company/example/">Peraton</a><p>Example Architect</p>
                    <a aria-label="Apply externally" href="/safety/go/?url={quote(employer, safe="")}">Apply</a>
                    <section><div><h2>About the job</h2></div>Design example systems and support engineering teams.</section></main>"""
                elif route.request.url == employer:
                    ref = "222" if self.wrong else "111"
                    html = f"""<title>Careers at Peraton | Example Architect</title>
                    <div class="section job-description"><h1>EXAMPLE ARCHITECT</h1><div>2026-111</div>
                    <a href="https://careers-peraton.icims.com/jobs/{ref}/example/job/login">APPLY NOW</a></div>
                    <div class="rte w-richtext">Design example systems for engineering teams.</div>
                    <div class="rte w-richtext">Example requirements</div><form>Private interest form</form>"""
                elif (
                    route.request.url
                    == "https://careers-peraton.icims.com/jobs/111/example/job/login"
                ):
                    html = """<h1>Example Architect</h1><p>Peraton</p>
                    <form><label>First name<input></label>
                    <label>Email address<input type=email></label>
                    <label>Payment information<input></label>
                    <label>Resume<input type=file onchange="upload(this)"></label>
                    <button type=submit onclick="fetch('/submit')">Submit</button></form>
                    <script>async function upload(e){
                    const data=new FormData();data.append('resume',e.files[0]);
                    if((await fetch('/uploadResume',{method:'POST',body:data})).ok)
                    e.insertAdjacentHTML('afterend','<span>Resume.pdf</span>')}</script>"""
                elif (
                    route.request.url.endswith("/uploadResume")
                    and self.upload
                    and self.upload.permits(route.request.frame.page, route.request)
                ):
                    self.uploads += 1
                    return await route.fulfill(status=200, body="ok")
                else:
                    self.submissions += 1
                    return await route.abort()
                await route.fulfill(content_type="text/html", body=html)

        with (
            TemporaryDirectory() as tmp,
            TestClient(create_app(Settings(Path(tmp))), headers=ORIGIN) as c,
        ):
            flow = c.app.state.job_flow
            b = flow.browser = SignedIn(Path(tmp))
            b.timeout = 2500
            response = c.post("/api/apply", json={"url": SEARCH}).json()
            self.assertEqual(response["status"], "RESOLVED", response)
            job = flow.read(response["thread"])["posting"]
            self.assertEqual(job["req"], "2026-111")
            self.assertIn("Example requirements", job["description"])
            self.assertNotIn("interest form", job["description"])
            self.assertEqual(job["ats"], "icims")
            from unittest.mock import patch
            from test_career_profile import document
            import socket

            base = c.app.state.resume_store.upload(
                "fixture.pdf",
                document(
                    "Example Tester",
                    "test@example.invalid",
                    "Experience",
                    "Built example software.",
                ),
            )
            c.app.state.career.save_setting(
                "contact:" + base["id"],
                dict(
                    resume_id=base["id"],
                    name="Example Tester",
                    email="test@example.invalid",
                ),
            )
            path = "/api/apply/" + response["key"]
            original = c.post(
                path + "/preview", json={"automatic": True, "skip": True}
            ).json()["original"]
            version = c.post(
                path + "/original",
                json=dict(
                    approved=True, base=base["id"], checksum=original["checksum"]
                ),
            ).json()
            payload = dict(authorized=True, version=version["id"])
            self.assertEqual(
                c.post(
                    path + "/prepare", json=dict(payload, authorized=False)
                ).status_code,
                403,
            )
            with patch(
                "backend.computer_use.public_host", side_effect=socket.gaierror()
            ):
                self.assertEqual(
                    c.post(path + "/prepare", json=payload).json()["status"],
                    "HOST_UNAVAILABLE",
                )
            with patch("backend.computer_use.public_host", return_value=True):
                review = c.post(path + "/prepare", json=payload).json()
            self.assertEqual(review["status"], "UNKNOWN_QUESTION", review)
            self.assertEqual(review["review"]["fields"], ["first", "email", "resume"])
            self.assertEqual(b.uploads, 1)
            self.assertEqual(c.post(path + "/prepare", json=payload).status_code, 409)
            b.wrong = True
            self.assertEqual(
                c.post("/api/apply", json={"url": LINK}).json()["status"],
                "IDENTITY_MISMATCH",
            )
            self.assertEqual(b.submissions, 0)

    def test_workday_brand_and_conflict(self):
        url = "https://sample.wd1.myworkdayjobs.com/North_West_Tools_Career_Site/job/Remote/Architect_REQ-1234"

        class Tenant(FixtureBrowser):
            conflict = False

            async def route(self, route):
                if route.request.url != url:
                    return await route.abort()
                employer = '<div data-company>Different</div>' if self.conflict else ''
                metadata = '<script type="application/ld+json">{"title":"Architect","hiringOrganization":{"name":"North West & Tools LLC"}}</script>' if self.conflict else ""
                await route.fulfill(content_type="text/html", body=f"""
                    {metadata}
                    <img data-automation-id="logo" alt="search for jobs">{employer}
                    <h1 data-automation-id="jobPostingHeader">Architect</h1>
                    <div data-automation-id="requisitionId">job requisition id<br>REQ-1234</div>
                    <div data-automation-id="jobPostingDescription">Build public services for North West &amp; Tools in a distributed team.</div>
                    <a href="/apply">Apply</a>""")

        with TemporaryDirectory() as tmp, TestClient(create_app(Settings(Path(tmp))), headers=ORIGIN) as c:
            flow = c.app.state.job_flow
            flow.browser = Tenant(Path(tmp))
            result = c.post("/api/apply", json={"url":url}).json()
            self.assertEqual(result["status"], "RESOLVED")
            self.assertIn("North West & Tools", flow.read(result["thread"])["identity"]["company"])
            self.assertTrue(c.post("/api/apply/posting-view", json={"url":url, "thread":result["thread"]}).json()["image"])
            flow.browser.conflict = True
            self.assertEqual(c.post("/api/apply", json={"url":url}).json()["status"], "IDENTITY_MISMATCH")

    def test_workday_rendered_identity(self):
        class Tenant(FixtureBrowser):
            async def route(self, route):
                if route.request.url != ATS:
                    return await route.abort()
                await route.fulfill(
                    content_type="text/html",
                    body=f"""
                <script type="application/ld+json">{{"title":"{TITLE}","hiringOrganization":{{"name":"0101 The Huntington National Bank"}}}}</script>
                <h1><img alt="Logo"></h1><div data-automation-id="jobPostingHeader">{TITLE}</div>
                <div data-automation-id="requisitionId">job requisition id<br>R0076135</div>
                <div data-automation-id="jobPostingDescription">Design and review software for Huntington teams.</div>
                <a href="/apply">Apply</a>""",
                )

        with (
            TemporaryDirectory() as tmp,
            TestClient(create_app(Settings(Path(tmp))), headers=ORIGIN) as c,
        ):
            flow = c.app.state.job_flow
            flow.browser = Tenant(Path(tmp))
            flow.browser.timeout = 2000
            result = c.post("/api/apply", json={"url": ATS}).json()
            self.assertEqual(result["status"], "RESOLVED")
            self.assertEqual(
                flow.read(result["thread"])["identity"],
                dict(company=COMPANY, title=TITLE, req="R0076135"),
            )

    def test_transitions(self):
        with (
            TemporaryDirectory() as tmp,
            TestClient(create_app(Settings(Path(tmp))), headers=ORIGIN) as c,
        ):
            flow = c.app.state.job_flow
            b = flow.browser = FixtureBrowser(Path(tmp))
            b.timeout = 3000

            def start():
                return c.post("/api/apply", json={"url": SEARCH}).json()

            def resume(r):
                return c.post("/api/apply/resolution/" + r["thread"] + "/resume").json()

            row = start()
            self.assertEqual(row["status"], "LOGIN_REQUIRED", row)
            b.signed_in = b.expired = True
            row = resume(row)
            self.assertEqual(row["status"], "LOGIN_REQUIRED", row)
            b.expired = False
            row = resume(row)
            self.assertEqual(row["status"], "RESOLVED", row)
            saved = flow.read(row["thread"])
            self.assertEqual(saved["ats_url"], ATS)
            self.assertEqual(
                saved["identity"], dict(company=COMPANY, title=TITLE, req="R0076135")
            )
            b.popup = False
            b.mismatch = True
            self.assertEqual(start()["status"], "IDENTITY_MISMATCH")
            b.closed = True
            self.assertEqual(start()["status"], "CLOSED")
            self.assertEqual(b.submissions, 0)
            self.assertEqual(b.uploads, 0)

    def test_agent_paste_and_prepare(self):
        import json
        import socket
        import time
        from threading import Thread
        import uvicorn
        from playwright.sync_api import sync_playwright
        from test_career_profile import document

        with (
            TemporaryDirectory() as tmp,
            socket.socket() as sock,
            sync_playwright() as pw,
        ):
            root = Path(tmp)
            from unittest.mock import patch

            writer = self.enterContext(
                patch("backend.resume_pipeline.openai_responder")
            ).return_value
            writer.return_value = json.dumps(
                dict(
                    gaps=[],
                    criteria=[
                        dict(
                            quote="Required Python tools",
                            priority="required",
                            match="DIRECT",
                            sources=["b3"],
                        ),
                        dict(
                            quote="Python services for teams",
                            priority="responsibility",
                            match="TRANSFERABLE",
                            sources=["b5"],
                        ),
                    ],
                    edits=[
                        dict(
                            id="b3",
                            text="Built reliable Python tools.",
                            sources=["b3"],
                            criterion=0,
                        ),
                        dict(
                            id="b5",
                            text="Built Python services for 12 teams.",
                            sources=["b5"],
                            criterion=1,
                        ),
                    ],
                )
            )
            app = create_app(
                Settings(root, provider="openai", model="demo", openai_key="synthetic")
            )
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
            thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                self.assertTrue(server.started)
                b = app.state.job_flow.browser = FixtureBrowser(root)
                b.timeout = 4000
                store = app.state.career
                base = app.state.resume_store.upload(
                    "sample.pdf",
                    document(
                        "Example Tester",
                        "test@example.invalid",
                        "Professional Summary",
                        "Built reliable Python tools for engineering teams.",
                        "Experience",
                        "- Developed Python services for 12 teams.",
                    ),
                )
                store.save_setting(
                    "contact:" + base["id"],
                    dict(
                        resume_id=base["id"],
                        name="Example Tester",
                        email="test@example.invalid",
                    ),
                )
                from backend.form_answers import remember
                remember(store, {}, "github", "https://github.com/example")
                store.save_setting("model_choice", "openai")
                app.state.models.connected = True
                browser = pw.chromium.launch(channel="msedge")
                page = browser.new_page()
                page.route(
                    "**/*",
                    lambda r: (
                        r.continue_()
                        if r.request.url.startswith(url + "/")
                        else r.abort()
                    ),
                )
                page.set_default_timeout(12000)
                page.goto(url)
                page.get_by_text("Which job interests you?").wait_for()
                page.locator("#utterance").evaluate(
                    """(e,url)=>{
                  e.value=url;e.dispatchEvent(new InputEvent('input',{inputType:'insertFromPaste',bubbles:true}))
                }""",
                    SEARCH,
                )
                btn = lambda title: page.locator("#choices").get_by_role(
                    "button", name=title, exact=True
                )
                btn("Continue").wait_for()
                self.assertEqual(page.inner_text("#viewer-title"), "Sign in")
                tid = store.setting("resolution:pending")
                page.reload()
                btn("Continue").wait_for()
                btn("Take control").click()
                b.signed_in = True
                def reply(text):
                    page.locator("#utterance").fill(text)
                    page.locator("#utterance").press("Enter")

                reply("I'm signed in")
                btn("Tailor resume").click()
                btn("Confirm accuracy and save").click()
                from backend.workday import open_form
                attempts = []
                legacy = ["IDENTITY_MISMATCH", "TIMEOUT"]
                async def interrupted(flow):
                    if legacy:
                        raise Stop(legacy.pop())
                    b.test_loop = asyncio.get_running_loop()
                    attempts.append(flow.browser.pages[tid])
                    if len(attempts) < 3:
                        raise TimeoutError
                    await open_form(flow)

                self.enterContext(patch("backend.workday.open_form", interrupted))
                page.once("dialog", lambda d: d.accept())
                btn("Autofill application").click()
                page.wait_for_function("()=>document.querySelector('#viewer-title').textContent==='TIMEOUT'")
                self.assertEqual(b.uploads, 0)
                page.reload()
                page.once("dialog", lambda d: d.accept())
                btn("Autofill application").click()
                page.wait_for_function("()=>document.querySelector('#viewer-title').textContent==='IDENTITY MISMATCH'")
                self.assertEqual(b.uploads, 0)
                page.reload()
                page.once("dialog", lambda d: d.accept())
                btn("Autofill application").click()
                for _ in range(2):
                    btn("Take control").click()
                    btn("Take control").wait_for(state="hidden")
                    self.assertEqual(app.state.job_flow.read(tid)["status"], "FORM_HELP")
                    self.assertEqual(b.uploads, 0)
                    btn("Continue").click()

                page.wait_for_function(
                    "()=>document.querySelector('#viewer-title').textContent==='Your answer'"
                )
                f = app.state.job_flow.read(tid)
                self.assertEqual(page.inner_text("#journey [aria-current=step]"), "Autofill application")
                self.assertEqual(f["status"], "UNKNOWN_QUESTION")
                self.assertEqual(len(set(attempts)), 1)
                self.assertEqual(writer.call_count, 1)
                self.assertEqual(set(f["artifacts"]), {"pdf", "docx"})
                self.assertEqual(f["saved_version"], f["version"])
                from io import BytesIO
                from pypdf import PdfReader
                from docx import Document

                pdf = PdfReader(
                    BytesIO(page.request.get(url + f["artifacts"]["pdf"]).body())
                )
                word = Document(
                    BytesIO(page.request.get(url + f["artifacts"]["docx"]).body())
                )
                self.assertIn(len(pdf.pages), (1, 2))
                self.assertEqual(word.paragraphs[1].text, "Python")
                self.assertIn("12 teams", pdf.pages[0].extract_text())
                self.assertIn("Full Name", f["review"]["fields"])
                self.assertEqual(b.uploads, 1)
                self.assertEqual(b.submissions, 0)
                self.assertNotIn("secret", json.dumps(f["trace"]))
                self.assertNotIn("test@example", json.dumps(f["trace"]))
                self.assertIn("Published range", str(f["review"]["remaining"]))
                duplicate = page.request.post(
                    url + "/api/apply/" + f["key"] + "/prepare",
                    headers={"Origin": url},
                    data={"version": f["version"], "authorized": True},
                )
                self.assertEqual(duplicate.status, 409)
                self.assertEqual(b.uploads, 1)
                page.reload()
                btn("Skip for now").wait_for()
                self.assertIn("GitHub Profile", f["review"]["fields"])
                reply("178500")
                btn("Fill and remember").click()
                page.get_by_text("LinkedIn Profile?", exact=False).last.wait_for()
                btn("Take control").click()
                btn("Use once").wait_for()

                async def edit_link(label, value):
                    await b.pages[tid].get_by_label(label, exact=True).fill(value)

                asyncio.run_coroutine_threadsafe(
                    edit_link("LinkedIn Profile", "https://www.linkedin.com/in/example/"), b.test_loop
                ).result(timeout=5)
                btn("Use once").click()
                page.get_by_text("Other Website / Portfolio?", exact=False).last.wait_for()
                btn("Take control").click()
                btn("Use once").wait_for()
                asyncio.run_coroutine_threadsafe(
                    edit_link("Other Website / Portfolio", "https://example.org/"), b.test_loop
                ).result(timeout=5)
                btn("Continue").click()
                page.get_by_text("2 questions", exact=False).last.wait_for()
                reply("yes")
                page.get_by_text("one Yes or No", exact=False).wait_for()
                reply("no, yes")
                btn("Fill and remember preferences").click()
                page.wait_for_function(
                    "()=>document.querySelector('#viewer-title').textContent==='Review your application'"
                )
                self.assertEqual(page.inner_text("#journey [aria-current=step]"), "Review & submit")
                from backend.application_choices import approved
                from backend.workday import SALARY

                saved = [r["payload"] for r in store.records("answer")]
                self.assertFalse(any(r["question"] == "LinkedIn Profile" for r in saved))
                self.assertTrue(any(r["answer"] == "https://example.org/" and
                                    r["applicability"] == "Application profile" for r in saved))
                final = app.state.job_flow.read(tid)
                self.assertEqual(final["review"]["step"], "Review")
                self.assertEqual(final["advance_attempts"], ["Autofill with Resume", "My Information", "Application Questions 1 of 2", "Application Questions 2 of 2"])
                self.assertTrue(any(r["question"]=="Are you willing to travel?" and r["answer"]=="No" for r in saved))
                self.assertFalse(any("background check" in r["question"] for r in saved))
                self.assertIn("GitHub Profile", final["review"]["reused"])
                self.assertEqual(approved(store, f["posting"])[SALARY], "178500")
                self.assertNotIn(SALARY, approved(store, dict(f["posting"], id="other")))
                self.assertNotIn("178500", json.dumps(app.state.job_flow.read(tid)["trace"]))
                async def verify_reuse():
                    from backend.workday import FORM
                    from backend.workday_steps import STEP, SAFE_NEXT
                    from backend.workday import review_fields, manual_answer, watch_manual_edit
                    from types import SimpleNamespace

                    other = await b.context.new_page()
                    try:
                        await other.goto(ATS)
                        await other.locator("[data-company]").wait_for()
                        await other.evaluate("""()=>document.body.insertAdjacentHTML('beforeend',
                            '<label>Other Website / Portfolio<input type=url></label>')""")
                        check = dict(f, thread="new", posting=dict(f["posting"], id="other"),
                                     review={"fields": []}, handled=[])
                        flow = SimpleNamespace(current=check, store=store,
                                               browser=SimpleNamespace(pages={"new": other}))
                        await review_fields(flow)
                        box = other.get_by_label("Other Website / Portfolio", exact=True)
                        self.assertEqual(await box.input_value(), "https://example.org/")
                        self.assertNotIn("question", check["review"])
                        await other.evaluate("""()=>document.body.insertAdjacentHTML('beforeend',
                            '<h2>Application Questions</h2><label>Are you willing to travel?<select><option value=""></option><option>Yes</option><option>No</option></select></label>')""")
                        check["review"]["step"] = "Application Questions"
                        await review_fields(flow)
                        self.assertEqual(await other.locator("select").input_value(), "No")
                        self.assertIn("Are you willing to travel?", check["review"]["reused"])
                        handle = await box.element_handle()
                        watch = await watch_manual_edit(handle)
                        await box.evaluate("""e=>{
                            e.value='https://changed.example.org/';
                            e.dispatchEvent(new Event('input',{bubbles:true}));
                        }""")
                        self.assertIsNone(await manual_answer(
                            other, check, "Other Website / Portfolio", handle, watch))
                        await other.set_content('<button type="button">Apply Manually</button>')
                        self.assertEqual(await other.evaluate(FORM), "MANUAL")
                        await other.set_content('<h2>My Information</h2><input type="text">')
                        self.assertEqual(await other.evaluate(FORM), "CONTACT")
                        await other.set_content('<h2>Review</h2><button type="submit" data-automation-id="pageFooterNextButton">Next</button>')
                        self.assertEqual((await other.evaluate(STEP))["step"], "Review")
                        self.assertFalse(await other.locator("button").evaluate(SAFE_NEXT))
                        await other.set_content('<h2>Application Questions</h2><button type="button" aria-label="Submit" data-automation-id="pageFooterNextButton">Continue</button>')
                        self.assertTrue((await other.evaluate(STEP))["final"])
                        self.assertFalse(await other.locator("button").evaluate(SAFE_NEXT))
                    finally:
                        await other.close()

                asyncio.run_coroutine_threadsafe(verify_reuse(), b.test_loop).result(timeout=8)
                self.assertNotIn("https://example.org/", json.dumps(app.state.job_flow.read(tid)["trace"]))
                replay = page.request.post(
                    url + "/api/apply/resolution/" + tid + "/answer",
                    headers={"Origin": url},
                    data={"token": f["review"]["question"]["token"], "action": "skip"},
                )
                self.assertEqual(replay.status, 409)
                page.reload()
                handoff_url = url + "/api/apply/resolution/" + tid + "/browser"
                with page.expect_response(lambda r: r.url == handoff_url) as opened:
                    btn("Open Agent Browser").click()
                token = opened.value.json()["token"]
                page.locator("#alternate img").wait_for()
                btn("Take control").click()
                page.get_by_text("Preview paused for privacy.", exact=False).wait_for()

                def control(action, ticket):
                    return page.request.post(
                        handoff_url, headers={"Origin": url},
                        data={"action": action, "version": f["version"], "token": ticket},
                    )

                self.assertEqual(control("resume", "stale").status, 409)
                self.assertEqual(control("frame", token).json(), {"status": "PRIVATE"})
                self.assertEqual(control("submit", token).status, 422)
                reply("Done")
                page.locator("#alternate img").wait_for()
                btn("Empty or unsure").click()
                page.get_by_text("Keep the draft open.", exact=False).wait_for()
                self.assertEqual(btn("Autofill application").count(), 0)
                self.assertEqual(b.uploads, 1)
                self.assertEqual(b.submissions, 0)
                if os.getenv("HQM_TRACE_TEST"):
                    print("Agent trace", json.dumps(f["trace"]))
                browser.close()
            finally:
                server.should_exit = True
                thread.join(8)
