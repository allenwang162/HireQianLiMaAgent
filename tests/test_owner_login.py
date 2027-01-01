import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from playwright.async_api import async_playwright
from backend.job_browser import JobBrowser


@unittest.skipUnless(os.getenv("HQM_BROWSER_TEST"), "Requires Edge")
class OwnerLogin(unittest.IsolatedAsyncioTestCase):
    async def test_chat_login_opens_only_entry(self):
        from backend.workday_control import open_sign_in
        url = "https://sample.wd1.myworkdayjobs.com/Careers/job/City/Engineer_R123"
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            await page.route("**/*", lambda r:r.fulfill(content_type="text/html", body="fixture"))
            await page.goto(url)
            agent = SimpleNamespace(pages={"t":page}, human=set())
            f = dict(thread="t", ats_url=url)
            with patch("backend.workday.confirm_identity", AsyncMock()):
                await page.set_content("""<button type=button onclick="this.hidden=true;document.querySelector('input').hidden=false">Sign In</button>
                    <input type=password hidden><button onclick="window.bad=true">Submit</button>""")
                await open_sign_in(agent,page,f)
                self.assertTrue(await page.locator("input").is_visible())
                self.assertEqual(await open_sign_in(agent,page,f),"PRIVATE_LOGIN")
                await page.set_content('<form><button type=submit onclick="window.bad=true">Sign In</button></form>')
                await open_sign_in(agent,page,f)
                self.assertFalse(await page.evaluate("!!window.bad"))
            await browser.close()

    async def test_owner_gesture_is_scoped_and_single_use(self):
        origin = "https://example.wd1.myworkdayjobs.com"
        url = origin + "/Careers/job/City/Engineer_R123"
        endpoint = origin + "/wday/cxs/example/Careers/createAccount"
        agent = JobBrowser(Path("."))
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            await page.route("**/*", lambda route: route.fulfill(
                content_type="text/html", body="<input type=password><input type=password><button>Create Account</button>"
            ))
            await page.goto(url)

            async def allowed(target, media="application/x-www-form-urlencoded", kind="fetch", frame=None, redirected=None):
                request = SimpleNamespace(method="POST", url=target, frame=frame or page.main_frame, redirected_from=redirected,
                                          headers={"content-type": media}, resource_type=kind)
                route = SimpleNamespace(request=request, abort=AsyncMock(), continue_=AsyncMock())
                with patch("backend.job_browser.public_host", AsyncMock(return_value=True)):
                    await agent.route(route)
                return route.continue_.await_count == 1

            self.assertFalse(await agent.owner_login(page, url))
            agent.human.add(page)
            self.assertFalse(await allowed(endpoint))
            self.assertTrue(await agent.owner_login(page, url))
            await page.evaluate("document.querySelector('button').click()")
            self.assertFalse(await allowed(endpoint))
            self.assertIn(page, agent.blocked_auth)
            await page.click("button")
            for target in (endpoint.replace("Careers", "Other"), endpoint.replace("example.", "other."),
                           endpoint + "/submit", endpoint + "?redirect=x", origin + "/apply"):
                self.assertFalse(await allowed(target))
            self.assertTrue(await allowed(endpoint))
            self.assertFalse(await allowed(endpoint))
            await page.click("button")
            register = origin + "/en-US/Careers/register"
            for reason, target, options in (
                ("destination", register.replace("example.", "other."), {}),
                ("frame", register, {"frame": SimpleNamespace(page=page)}),
                ("redirect", register, {"redirected": object()}),
                ("query", register + "?opaque=private", {}),
            ):
                with self.subTest(reason=reason):
                    self.assertFalse(await allowed(target, **options))
                    self.assertEqual(await agent.login_signal(page), reason)
            for bad in ("/en-US/Other/register", "/en-US/Careers/register/submit",
                        "/Careers/register?next=apply", "/Careers/submit"):
                self.assertFalse(await allowed(origin + bad))
            self.assertFalse(await allowed(register, "application/json"))
            self.assertFalse(await allowed(register, kind="document"))
            self.assertTrue(await allowed(register, "application/x-www-form-urlencoded; charset=UTF-8"))
            self.assertFalse(await allowed(register))
            await page.click("button")
            self.assertTrue(await allowed(origin + "/Careers/register", kind="xhr"))
            await page.click("button")
            self.assertTrue(await allowed(origin + "//Careers/register"))
            await page.click("button")
            await page.goto(url.replace("example.", "other."))
            self.assertFalse(await allowed(register))
            self.assertEqual(await agent.login_signal(page), "page_origin")
            agent.end_registration(page)
            self.assertFalse(await allowed(register))
            self.assertFalse(await allowed(endpoint))
            self.assertNotIn(page, agent.blocked_auth)
            await browser.close()

    async def test_rendered_click_and_intercepted_fetch(self):
        url = "https://example.wd1.myworkdayjobs.com/Test_Site/job/Town/Role_R1"
        agent = JobBrowser(Path("."))
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            outcomes = []

            async def intercept(route):
                if route.request.url == url:
                    return await route.fulfill(content_type="text/html", body="""
                        <input type=password><input type=text>
                        <div role=button data-automation-id=createAccountSubmitButton>
                          <span>Create Account</span>
                        </div>
                        <script>
                        document.querySelector('div').onclick=async()=>{
                          await fetch('/en-US/Test_Site/register',{
                            method:'POST',body:new URLSearchParams()
                          }).catch(()=>{});
                          document.title='checked';
                        }
                        </script>""")

                async def accept():
                    outcomes.append('allowed')
                    await route.fulfill(status=200, body='{}')

                with patch("backend.job_browser.public_host", AsyncMock(return_value=True)):
                    await agent.route(SimpleNamespace(request=route.request, continue_=accept, abort=route.abort))

            await page.route("**/*", intercept)
            await page.goto(url)
            agent.human.add(page)
            self.assertTrue(await agent.owner_login(page, url))
            await page.evaluate("document.querySelector('span').click()")
            await page.wait_for_function("document.title==='checked'")
            self.assertEqual(await agent.login_signal(page), "gesture")
            await page.evaluate("document.title=''")
            await page.click("span")
            await page.wait_for_function("document.title==='checked'")
            self.assertEqual(await agent.login_signal(page), "allowed")
            self.assertEqual(outcomes, ["allowed"])
            agent.end_registration(page)
            self.assertEqual(await agent.login_signal(page), "")
            await browser.close()

    async def test_error_takes_priority_over_cookie_notice(self):
        from backend.workday import handoff_hint
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            await page.set_content("""
                <div data-automation-id="legalNotice">
                  <button data-automation-id="legalNoticeDeclineButton">Decline</button>
                </div>""")
            self.assertIn("cookie notice", await handoff_hint(page))
            notice = await page.content()
            for message in ("Something is wrong", "Something went wrong"):
                await page.set_content(notice + "<div>Apply Manually</div>" + message)
                self.assertIn("Workday reported a problem", await handoff_hint(page))
            await browser.close()

    async def test_error_refresh_is_once_and_preserves_visible_inputs(self):
        from backend.workday import open_form, Stop
        url = "https://example.wd1.myworkdayjobs.com/Careers/job/City/Engineer_R123"
        f = dict(thread="test", ats_url=url, requisition="R123", posting=dict(company="Example"),
                 identity=dict(company="Example", title="Engineer", req="R123"))
        error = "<h1>Engineer</h1>Something went wrong. Please refresh the page."
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            pages = [error, "<h1>Engineer</h1><h2>My Information</h2><input>"]
            await page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=pages.pop(0)))
            await page.goto(url + "/apply/applyManually")
            from backend.workday import FORM, PROFILE_GATE
            gate = "<button>Continue with Workday Candidate Profile</button>"
            await page.set_content(gate + "<button>Apply Manually</button>")
            self.assertTrue(await page.evaluate(PROFILE_GATE))
            self.assertEqual(await page.evaluate(FORM), "LOGIN_REQUIRED")
            await page.set_content(gate + "<div>Verify you are human</div>")
            self.assertEqual(await page.evaluate(FORM), "CAPTCHA_REQUIRED")
            await page.set_content("<div hidden>" + gate + "</div>")
            self.assertFalse(await page.evaluate(PROFILE_GATE))
            await page.set_content(error)
            saves = []
            flow = SimpleNamespace(current=f, state=None, save=lambda: saves.append(True),
                                   trace=lambda *args: None,
                                   browser=SimpleNamespace(human=set(), pages={"test":page}, timeout=2000))
            with patch("backend.workday.approved"):
                await open_form(flow)
                self.assertTrue(f["recovery_attempted"])
                await page.set_content(error)
                with self.assertRaises(Stop):
                    await open_form(flow)
                del f["recovery_attempted"]
                await page.set_content(error + '<input value="keep">')
                with self.assertRaises(Stop):
                    await open_form(flow)
                self.assertEqual(await page.locator("input").input_value(), "keep")
                self.assertEqual(saves, [True])
            await browser.close()

    async def test_workday_application_backlink(self):
        from backend.workday import confirm_identity, Stop
        origin = "https://example.wd1.myworkdayjobs.com"
        url = origin + "/Careers/job/City/Engineer_R123"
        f = dict(ats_url=url, requisition="R123", posting=dict(company="Example"),
                 identity=dict(company="Example", title="Lead Engineer", req="R123"))
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            await page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=""))
            short = origin + "/en-US/Careers/job/Engineer_R123/apply/autofillWithResume"
            await page.goto(short)
            heading = "<h2>Lead <span>Engineer</span></h2>"
            link = f'<a href="{url}">Back to Job Posting</a>'
            await page.set_content(link + heading)
            self.assertEqual(await confirm_identity(page, f), "BACK_EXACT")
            await page.set_content(link.replace("/City/", "/") + heading)
            self.assertEqual(await confirm_identity(page, f), "BACK_ALIAS")
            control = '<a role="link" href="#">Back to Job Posting</a>'
            for html in (control+heading, link.replace("/Careers/", "/Other/")+heading,
                         link.replace("Engineer_", "Another_")+heading,
                         link + link.replace("R123", "R999") + heading, heading, link + "<h2>Different</h2>", link.replace("R123","R124")+heading,
                         link.replace("example.", "other.")+heading):
                await page.set_content(html)
                with self.assertRaises(Stop):
                    await confirm_identity(page, f)
            from backend.workday import application_binding, route_shape
            self.assertEqual(route_shape(short + "?secret=private", f), "site/job/role/apply/autofillWithResume")
            self.assertEqual(route_shape(short + "/private", f), "site/job/role/apply/autofillWithResume/other")
            f.update(thread="test", version="approved")
            for location in ("City%2C-State", "Other%20City", "Town-(US)"):
                variant = short.replace("/job/", "/job/" + location + "/")
                f["application_binding"] = application_binding(variant, f)
                self.assertTrue(f["application_binding"])
                await page.goto(variant)
                await page.set_content(control + heading)
                self.assertEqual(await confirm_identity(page, f), "ROUTE_CONFIRMED")
                draft = variant.removesuffix("/autofillWithResume")
                await page.goto(draft)
                await page.set_content(control + heading)
                self.assertEqual(await confirm_identity(page, f), "ROUTE_CONFIRMED")
                for changed in (dict(f,version="other"),dict(f,thread="other")):
                    with self.assertRaises(Stop):
                        await confirm_identity(page, changed)
                await page.goto(draft.replace(location, "Elsewhere"))
                await page.set_content(control + heading)
                with self.assertRaises(Stop):
                    await confirm_identity(page, f)
            for bad in ("..", "A%2FB", "A%5CB", "A%252FB", "A/B"):
                self.assertIsNone(application_binding(short.replace("/job/", "/job/" + bad + "/"), f))
            await page.goto(short)
            binding = application_binding(short + "?ignored=value#ignored", f)
            self.assertTrue(binding)
            self.assertEqual(binding, application_binding(short, f))
            self.assertNotIn("ignored", binding)
            for change in (short.replace("R123", "R124"), short.replace("example.", "other."),
                           short.replace("Careers", "Other"), short + "/submit"):
                self.assertIsNone(application_binding(change, f))
            f["application_binding"] = binding
            await page.set_content(control + heading)
            self.assertEqual(await confirm_identity(page, f), "ROUTE_CONFIRMED")
            for changed in (dict(f,version="other"),dict(f,thread="other")):
                with self.assertRaises(Stop):
                    await confirm_identity(page, changed)
            await page.set_content(link.replace("R123","R999") + heading)
            with self.assertRaises(Stop):
                await confirm_identity(page, f)
            await page.goto(url + "/apply/autofillWithResume")
            await page.set_content(control + heading)
            self.assertEqual(await confirm_identity(page, f), "BACK_CONTROL")
            await page.set_content(link.replace("/City/", "/Other-City/") + heading)
            self.assertEqual(await confirm_identity(page, f), "BACK_ALIAS")
            await page.goto(short.replace("R123", "R124"))
            await page.set_content(link + heading)
            with self.assertRaises(Stop):
                await confirm_identity(page, f)
            await browser.close()

    async def test_managed_workday_tab_reacquisition(self):
        from backend.workday_tabs import select_application
        url = "https://example.wd1.myworkdayjobs.com/Careers/job/City/Engineer_R123"
        target = url + "/apply/autofillWithResume"
        f = dict(thread="trial", ats_url=url, requisition="R123", posting=dict(company="Example"),
                 identity=dict(company="Example", title="Engineer", req="R123"))
        agent = JobBrowser(Path("."))
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            ctx = agent.context = await browser.new_context()
            await ctx.route("**/*", lambda r: r.fulfill(content_type="text/html",
                body="<h1>Engineer</h1><h2>Autofill with Resume</h2><div data-resume-upload>Upload</div>"))
            login = agent.pages["trial"] = await ctx.new_page()
            await login.goto(target)
            await login.set_content('<input type=password>')
            agent.human.add(login)
            other = await ctx.new_page()
            await other.goto(target.replace("R123","R999"))
            owned = agent.pages["another"] = await ctx.new_page()
            await owned.goto(target)
            async with login.expect_popup() as opened:
                await login.evaluate("url=>{window.open(url)}", target)
            popup = await opened.value
            await popup.wait_for_load_state()
            self.assertEqual(await select_application(agent, f), "TAB_SWITCHED")
            self.assertIs(agent.pages["trial"], popup)
            self.assertNotIn(login, agent.human)
            duplicate = await ctx.new_page()
            await duplicate.goto(target)
            self.assertEqual(await select_application(agent, f), "TAB_MULTIPLE")
            options = agent.tab_choices["trial"]
            self.assertEqual(set(options.values()), {popup, duplicate})
            key = next(k for k,v in options.items() if v is duplicate)
            await duplicate.goto(target.replace("R123","R888"))
            self.assertEqual(await select_application(agent, f, key), "TAB_MULTIPLE")
            self.assertIs(agent.pages["trial"], popup)
            await duplicate.goto(target)
            self.assertEqual(await select_application(agent, f), "TAB_MULTIPLE")
            key = next(k for k,v in agent.tab_choices["trial"].items() if v is duplicate)
            self.assertEqual(await select_application(agent, f, key), "TAB_SWITCHED")
            f["transfer_started"] = True
            self.assertEqual(await select_application(agent, f), "TAB_PINNED")
            self.assertIs(agent.pages["trial"], duplicate)
            await popup.close()
            self.assertEqual(await select_application(agent, f), "TAB_SAME")
            await browser.close()


class WorkdayWriteGuard(unittest.IsolatedAsyncioTestCase):
    async def test_owner_draft_traffic_expires_before_agent_actions(self):
        from unittest.mock import Mock
        agent = JobBrowser(Path("."))
        origin = "https://sample.wd1.myworkdayjobs.com"
        page = Mock(url=origin+"/Careers/job/City/Engineer_R123/apply")
        page.is_closed.return_value = False
        page.main_frame = SimpleNamespace(page=page)
        agent.pages["run"] = page
        req = SimpleNamespace(method="POST", frame=page.main_frame, resource_type="xhr",
                              url=origin+"/jobApplication/example/stepData")
        async def allowed():
            route = SimpleNamespace(request=req, abort=AsyncMock(), continue_=AsyncMock())
            with patch("backend.job_browser.public_host", AsyncMock(return_value=True)):
                await agent.route(route)
            return route.continue_.await_count == 1

        self.assertFalse(agent.give_control("other",page,origin))
        self.assertTrue(agent.give_control("run",page,origin))
        self.assertTrue(await allowed())
        self.assertFalse(agent.write_blocks)
        req.url=origin+"/jobApplication/example/submitApplication"
        self.assertFalse(await allowed())
        req.url="https://other.wd1.myworkdayjobs.com/jobApplication/example/stepData"
        self.assertFalse(await allowed())
        req.url=origin+"/jobApplication/example/stepData"
        agent.resume_control("run")
        self.assertFalse(await allowed())
        self.assertNotIn(page,agent.human)
        from backend.workday_control import Draft
        agent.drafts[page] = Draft(page,"run")
        self.assertTrue(await allowed())
        req.url=origin+"/jobApplication/example/submitApplication"
        self.assertFalse(await allowed())
        req.url=origin+"/jobApplication/example/stepData"
        page.url=page.url.replace("R123","R999")
        self.assertFalse(await allowed())

    async def test_manual_continue_records_only_fixed_codes(self):
        from unittest.mock import Mock
        agent = JobBrowser(Path("."))
        origin = "https://example.wd1.myworkdayjobs.com"
        page = Mock(url=origin + "/Careers/job/City/Engineer_R123/apply/autofillWithResume")
        agent.pages["run"] = page
        agent.human.add(page)
        agent.activity = Mock()
        for leaf, expected in [("attachments", "attachments"), ("private-id", "unknown"),
                               ("scanfile", "scanfile"), ("submit", None)]:
            agent.activity.reset_mock()
            request = SimpleNamespace(method="POST", frame=SimpleNamespace(page=page),
                url=origin+"/jobApplication/private-id/"+leaf+"?private-query")
            route = SimpleNamespace(request=request, abort=AsyncMock(), continue_=AsyncMock())
            with patch("backend.job_browser.public_host", AsyncMock(return_value=True)):
                await agent.route(route)
            route.abort.assert_awaited_once()
            route.continue_.assert_not_awaited()
            if expected:
                agent.activity.record.assert_called_with("browser", "BLOCKED_POST", expected, "run", level="warning")
                self.assertNotIn("private", str(agent.activity.mock_calls))
            else:
                agent.activity.record.assert_not_called()
        self.assertEqual(agent.write_blocks, {"run": "ATTACHMENT"})
        from backend.workday_steps import advance
        from backend.job_browser import Stop
        page.is_closed.return_value = False
        flow = SimpleNamespace(current={"thread": "run"}, browser=agent)
        with self.assertRaises(Stop) as caught:
            await advance(flow)
        self.assertEqual(caught.exception.status, "CHECK_TRANSFER")
        page.evaluate.assert_not_called()


@unittest.skipUnless(os.getenv("HQM_BROWSER_TEST"), "Requires Edge")
class RecoveryApply(unittest.IsolatedAsyncioTestCase):
    async def test_recover_from_verified_posting(self):
        from backend.workday_control import recover
        agent = JobBrowser(Path("."))
        url = "https://sample.wd1.myworkdayjobs.com/Careers/job/City/Engineer_R123"
        f = dict(ats_url=url, thread="t", identity=dict(company="Sample",title="Engineer",req="R123"))
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = agent.pages["t"] = await browser.new_page()
            await page.route("**/*", lambda r:r.fulfill(content_type="text/html", body="""
            <h1>Engineer</h1><div data-company>Sample</div><div data-requisition>R123</div>
            <p data-description>Manage software delivery for Sample development teams.</p>
            <button type=button id=apply>Apply</button><div id=options></div>
            <script>let clicks=0;document.querySelector('#apply').onclick=()=>{
              clicks++;options.innerHTML='<button type=button>Continue Application</button>';
              options.firstChild.onclick=()=>{clicks++; options.innerHTML='<input type=password>'}
            }</script>"""))
            await page.goto(url)
            self.assertEqual(await recover(agent,page,f), "LOGIN_REQUIRED")
            self.assertEqual(await page.evaluate("clicks"), 2)
            await page.goto(url)
            await page.evaluate("document.body.append('You already applied')")
            self.assertEqual(await recover(agent,page,f), "ALREADY_APPLIED")
            self.assertEqual(await page.evaluate("clicks"), 0)
            await page.goto(url)
            await page.evaluate("document.querySelector('button').setAttribute('aria-label','Submit')")
            self.assertEqual(await recover(agent,page,f), "CHECK")
            self.assertEqual(await page.evaluate("clicks"), 0)
            await browser.close()

    async def test_existing_application(self):
        from backend.workday_control import candidate_home
        url = "https://sample.wd1.myworkdayjobs.com/Careers/job/City/Engineer_R123"
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            context = await browser.new_context()
            page = await context.new_page()
            await page.context.route("**/*", lambda r:r.fulfill(content_type="text/html",
                body='<a href="/Careers/userHome">Candidate Home</a>' if r.request.url==url
                else '<li>R123 Engineer Under Review</li><li>R1234 Engineer Draft<a href="/en-US/Careers/job/City/Engineer_R1234/apply">Continue Application</a></li>'))
            await page.goto(url)
            f = dict(ats_url=url, requisition="R123", identity=dict(title="Engineer"))
            self.assertEqual(await candidate_home(page,f), "PRIOR")
            self.assertEqual(page.context.pages,[page])
            f["requisition"]="R1234"
            targets = []
            self.assertEqual(await candidate_home(page,f,targets), "DRAFT_FOUND")
            self.assertEqual(targets, ["https://sample.wd1.myworkdayjobs.com/en-US/Careers/job/City/Engineer_R1234/apply"])
            await browser.close()

    async def test_empty_upload(self):
        from backend.workday import empty_upload
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            await page.route("**/*",lambda r:r.fulfill(content_type="text/html",body="fixture"))
            await page.goto("https://huntington.wd12.myworkdayjobs.com/HNBcareers/job/City/Engineer_R123/apply/autofillWithResume")
            fixture = ('<p>Make completing your job application easier by uploading your resume or CV. '
                       'Your resume will be parsed to help fill in some of the application fields.</p>'
                       '<div data-resume-upload>Drop file here or Select file<input type=file></div>')
            await page.set_content(fixture+'<div role="alert"> </div><div role="progressbar" aria-label="Application steps">My Information</div>')
            self.assertTrue(await empty_upload(page))
            for extra in ["Uploading Resume…", '<div role="alert">Error</div>', '<div role="progressbar">Working</div>', "Resume.pdf","Other.docx","<progress></progress>","<input type=file>","Network Error","<input type=password>"]:
                await page.set_content(fixture+extra)
                self.assertFalse(await empty_upload(page),extra)
            await page.set_content(fixture)
            self.assertTrue(await empty_upload(page))
            await page.locator("input").set_input_files(dict(name="test.pdf",mimeType="application/pdf",buffer=b"test"))
            self.assertFalse(await empty_upload(page))
            await browser.close()

    async def test_attachment_readback(self):
        from backend.workday_control import saved_attachment
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            await page.route("**/*",lambda r:r.fulfill(content_type="text/html",body="fixture"))
            await page.goto("https://sample.wd1.myworkdayjobs.com/Careers/job/City/Engineer_R123/apply")
            self.assertEqual(await saved_attachment(page,b"approved"),"UNSEEN")
            await page.set_content('<div data-resume-upload><a href="https://other.example.org/file">Resume.pdf</a></div>')
            self.assertEqual(await saved_attachment(page,b"approved"),"NAME_ONLY")
            await page.set_content('<div data-resume-upload><a href="/wday/cxs/sample/resume/'+'a'*32+'">Resume.pdf</a></div>')
            response = SimpleNamespace(status=200,headers={"content-type":"application/pdf"},
                                       body=AsyncMock(return_value=b"approved"),dispose=AsyncMock())
            with patch.object(type(page.context.request),"get",AsyncMock(return_value=response)):
                self.assertEqual(await saved_attachment(page,b"approved"),"MATCH")
                self.assertEqual(await saved_attachment(page,b"other"),"DIFFERENT")
            await browser.close()

    async def test_experience_slot(self):
        from backend.workday_control import experience_area, experience_empty
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            await page.route("**/*",lambda r:r.fulfill(content_type="text/html", body="fixture"))
            await page.goto("https://huntington.wd12.myworkdayjobs.com/HNBcareers/job/City/Engineer_R123/apply")
            fixture = '<h2>My Experience</h2><section><h3>Resume/CV</h3>Drop file here or Select file<input type=file></section>'
            await page.set_content(fixture)
            from backend.workday_control import inspect_draft
            from backend.workday import UNANSWERED
            from backend.workday_questions import controls, REUSABLE
            label = "Are you willing to travel up to 35%?"
            await page.set_content(f'<label>{label}<select><option value=""></option><option>Yes</option><option>No</option></select></label>')
            self.assertEqual(list(await controls(page)), [label])
            self.assertNotIn(label, REUSABLE)
            await page.set_content('<label>Are you willing to travel up to 135%?<select><option value=""></option><option>Yes</option><option>No</option></select></label>')
            self.assertFalse(await controls(page))
            await page.set_content(fixture.replace("Resume/CV","Résumé or CV *").replace("Drop file here or ",""))
            self.assertEqual((await inspect_draft(page))[0],"EMPTY_EXPERIENCE")
            await page.set_content('<h2>My Experience</h2><div data-automation-id="formField-resume">Select file<input type=file></div>')
            self.assertEqual((await inspect_draft(page))[0],"EMPTY_EXPERIENCE")
            await page.set_content('<h2>Review</h2><button>Submit</button>')
            self.assertEqual((await inspect_draft(page))[0],"PERSONAL_REVIEW")
            await page.set_content('<label>Website (optional)<input type=url></label>')
            self.assertFalse(await page.evaluate(UNANSWERED))
            await page.locator("input").evaluate("e=>e.required=true")
            self.assertTrue(await page.evaluate(UNANSWERED))
            await page.set_content('<div role=combobox aria-required=true>Choose</div>')
            self.assertTrue(await page.evaluate(UNANSWERED))
            await page.set_content(fixture)
            area = await experience_area(page)
            self.assertTrue(await experience_empty(area))
            await page.locator('input').set_input_files(dict(name="test.pdf",mimeType="application/pdf",buffer=b"test"))
            self.assertFalse(await experience_empty(area))
            for text in ["Different.docx","<progress></progress>","<input type=file>","<button>Remove</button>"]:
                await page.set_content(fixture.replace('</section>',text+'</section>'))
                self.assertFalse(await experience_empty(await experience_area(page)))
            for html in [fixture.replace("Resume/CV","Cover letter"),fixture+fixture,fixture+'<button>Submit</button>']:
                await page.set_content(html)
                self.assertIsNone(await experience_area(page))
            await browser.close()

    async def test_experience_upload_once(self):
        from unittest.mock import MagicMock
        from backend.workday_control import experience_area, upload_experience
        from backend.workday import SCAN_PATH
        agent = JobBrowser(Path("."))
        pdf = b"%PDF-test-document"
        posts = []
        async with async_playwright() as driver:
            browser = await driver.chromium.launch(channel="msedge", headless=True)
            page = await browser.new_page()
            async def intercept(route):
                req = route.request
                if req.method == "POST":
                    posts.append(req.url)
                    if not agent.upload or not agent.upload.permits(page,req):
                        return await route.abort()
                    return await route.fulfill(status=200,body="ok")
                await route.fulfill(content_type="text/html", body="""
                <h2>My Experience</h2><section><h3>Resume/CV</h3>Drop file here or Select file<input type=file></section>
                <script>document.querySelector('input').onchange=async e=>{
                  const form=new FormData();form.append('file',e.target.files[0]);
                  const res=await fetch('"""+SCAN_PATH+"""',{method:'POST',body:form});
                  if(res.ok)document.querySelector('section').insertAdjacentHTML('beforeend','<a href="/wday/cxs/sample/resume/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa">Resume.pdf</a>');
                }</script>""")
            await page.route("**/*",intercept)
            await page.goto("https://huntington.wd12.myworkdayjobs.com/HNBcareers/job/City/Engineer_R123/apply")
            area=await experience_area(page)
            flow=SimpleNamespace(browser=agent,store=MagicMock(),state=MagicMock())
            f={"thread":"t","key":"k"}
            response=SimpleNamespace(status=200,headers={"content-type":"application/pdf"},
                body=AsyncMock(return_value=pdf),dispose=AsyncMock())
            with patch("backend.workday.confirm_identity",AsyncMock()),patch("backend.workday.approved",return_value=(pdf,{})),patch("backend.opportunities.put"),patch.object(type(page.context.request),"get",AsyncMock(return_value=response)):
                self.assertEqual(await upload_experience(flow,f,page,area,pdf),"MATCH")
                self.assertEqual(await upload_experience(flow,f,page,area,pdf),"CHECK")
                self.assertEqual(len(posts),1)
                self.assertIsNone(agent.upload)
            await browser.close()
