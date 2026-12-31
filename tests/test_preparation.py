"""APP-001–008. In-memory documents and isolated, offline browser fixtures."""
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase, skipUnless
from unittest.mock import patch
import os

from fastapi import HTTPException
from playwright.async_api import async_playwright

from backend.preparation import Gate, Packet, GRAPH, STORAGE, fill, verify_live, Sessions


def sample(provider):
    url = ("https://jobs.ashbyhq.com/sample/abc/application" if provider == "ashby"
           else "https://job-boards.greenhouse.io/sample/jobs/123")
    job = dict(url=url, title="Test engineer", board=provider + ":sample", id="abc")
    return Packet(job, "version", dict(name="Test Person", email="person@example.org"), b"%PDF-synthetic")


class GuardTests(TestCase):
    def test_block_submission_and_foreign_requests(self):
        gate = Gate(sample("ashby"))
        for url in (GRAPH, "https://jobs.ashbyhq.com/submit", "https://example.org/"):
            req = SimpleNamespace(url=url, method="POST", post_data_json=dict(
                operationName="SubmitApplication", variables={}, query="mutation SubmitApplication"))
            self.assertFalse(gate.allowed(req))
        gate.loading = False
        gate.armed = True
        self.assertFalse(gate.allowed(req))
        self.assertFalse(gate.allowed(SimpleNamespace(url=GRAPH, method="GET")))

    def test_untrusted_draft_mutation(self):
        gate = Gate(sample("ashby"))
        gate.form = ("form", "definition")
        gate.expected["field"] = True
        gate.uploaded = gate.sent = True
        for name in ("ApiSetFormValue", "ApiSetFormValueToFile"):
            data = dict(operationName=name, variables={}, query="mutation " + name + " { submit }")
            self.assertFalse(gate.allowed(SimpleNamespace(url=GRAPH, method="POST", post_data_json=data)))

    def test_only_selected_pdf_once(self):
        gate = Gate(sample("greenhouse"))
        req = SimpleNamespace(url=STORAGE["greenhouse"], method="POST",
                              headers={"content-type": "multipart/form-data; boundary=test"},
                              post_data_buffer=b"other")
        gate.loading = False
        gate.armed = True
        self.assertFalse(gate.allowed(req))
        req.post_data_buffer = gate.item.pdf
        self.assertTrue(gate.allowed(req))
        self.assertFalse(gate.allowed(req))

    def test_closed_or_changed(self):
        job = sample("ashby").job
        for row in (None, dict(job, title="Other")):
            with patch("backend.apply.read_posting", return_value=row), self.assertRaises(HTTPException):
                verify_live(job)


@skipUnless(os.environ.get("HQM_BROWSER_TEST"), "opt-in local Edge test")
class BrowserTests(IsolatedAsyncioTestCase):
    async def test_choices_and_lost_attachment(self):
        from backend.application_choices import choose_binary, choose_location
        from backend.preparation import verify_attachment
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge")
            gate = Gate(sample("ashby"))
            page = await browser.new_page()
            html = """<h1>Test engineer</h1><div data-field-path="_systemfield_resume">Resume.pdf</div>
            <main><input role=combobox aria-controls=cities aria-expanded=true>
            <button type=button aria-pressed=false onclick="this.setAttribute('aria-pressed','true')">Yes</button>
            <button type=button aria-pressed=false>No</button></main>
            <aside><label><input type=radio name=s>Yes, I will need sponsorship</label>
            <label><input type=radio name=s>No, I won't need sponsorship</label></aside>
            <div id=cities><div role=option onclick="let b=document.querySelector('input');
            b.value=this.innerText;b.setAttribute('aria-expanded','false')">Example, Ohio, United States</div></div>"""
            await page.route("**/*", lambda r: r.fulfill(body=html, content_type="text/html"))
            await page.goto(gate.item.job["url"])
            group = page.locator("main")
            self.assertTrue(await choose_location(group, gate, "Example, Ohio, United States"))
            self.assertTrue(await choose_binary(group, "Yes", False))
            self.assertFalse(await choose_binary(group, "No", False))
            self.assertTrue(await choose_binary(page.locator("aside"), "No", True))
            gate.uploaded = True
            gate.form = ("form", "definition")
            with self.assertRaises(HTTPException):
                await verify_attachment(page, gate)
            gate.acknowledged.add("_systemfield_resume")
            await verify_attachment(page, gate)
            await page.locator("div").first.evaluate("e=>e.remove()")
            with self.assertRaises(HTTPException):
                await verify_attachment(page, gate)
            await browser.close()

    async def test_extra_fields(self):
        from backend.preparation import additional_fields
        from backend.form_answers import BLANK
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge")
            page = await browser.new_page()
            item = sample("ashby")
            html = """<h1>Test engineer</h1>
            <label>Legal First Name<input id="first"></label>
            <label>Preferred Pronouns<input id="pronouns"></label>
            <label>GitHub Profile<input id="github"></label>
            <label>Name Pronunciation<input id="say"></label>
            <label>Legal Last Name<input id="last" value="Existing"></label>
            <label>Consent<input type="checkbox"></label>"""
            await page.route("**/*", lambda route: route.fulfill(body=html,content_type="text/html"))
            await page.goto(item.job["url"])
            done, pending = await additional_fields(page,item,dict(first="Test",last="Person",
                                                                   pronouns="they",github=BLANK))
            self.assertEqual(done, ["first","pronouns"])
            self.assertEqual(pending, {"pronunciation":"say"})
            self.assertEqual(await page.locator("#last").input_value(), "Existing")
            self.assertEqual(await page.locator("#first").input_value(), "Test")
            self.assertFalse(await page.locator("[type=checkbox]").is_checked())
            await browser.close()

    async def test_review_only(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge")
            for provider in ("ashby", "greenhouse"):
                gate = Gate(sample(provider))
                page = await browser.new_page()
                ashby = provider == "ashby"
                fields = ('<input id="_systemfield_name"><input id="_systemfield_email">' if ashby
                          else '<input id="first_name"><input id="last_name"><input id="email">')
                key = "_systemfield_resume" if ashby else "resume"
                html = f"""<h1>Test engineer</h1><form>{fields}<input type="checkbox">
                <input type=file id=cover_letter><input type=file id="{key}"
                onchange="document.querySelector('output').textContent=this.files[0].name">
                <div data-field-path="_systemfield_resume"><output></output></div><button>Submit</button></form>"""
                await page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html"))
                await page.goto(gate.item.job["url"])
                email = "#_systemfield_email" if ashby else "#email"
                await page.locator("#"+key).evaluate("""(f, args)=>f.addEventListener('change',()=>{
                    const field=document.querySelector(args[0]);
                    field.value=args[1];
                    if(!args[1])setTimeout(()=>{field.value='';field.dataset.cleared='yes'},400);
                })""", [email, "" if ashby else "different@example.org"])
                if ashby:
                    gate.form = ("form", "definition")
                    gate.acknowledged.add("_systemfield_resume")
                gate.uploaded = True  # simulate successful storage response without external traffic
                async def recheck():
                    self.assertEqual(page.url, gate.item.job["url"])
                result = await fill(page, gate, recheck)
                if ashby:
                    self.assertEqual(await page.locator(email).get_attribute("data-cleared"), "yes")
                self.assertEqual("email" in result, ashby)
                self.assertEqual(gate.needs_review, [] if ashby else ["email"])
                self.assertEqual(await page.locator(email).input_value(),
                                 "person@example.org" if ashby else "different@example.org")
                sessions = Sessions()
                sessions.reviews["job"] = ("version", page, gate.item.job)
                sessions.views["job"] = sessions.reviews["job"]
                self.assertEqual((await sessions.frame("job", "wrong"))["status"], "unavailable")
                await sessions.window(page, "minimized")
                frame = await sessions.frame("job", "version")
                self.assertEqual(frame["status"], "review")
                self.assertTrue(frame["image"])
                controls = frame["controls"]
                self.assertEqual(len(controls), 2 if ashby else 3)
                answer = next(c for c in controls if "email" in c["label"])
                edit = (answer["token"], answer["value"], "updated@example.org")
                with self.assertRaises(HTTPException):
                    await sessions.edit("job", "wrong", *edit)
                await sessions.edit("job", "version", *edit)
                self.assertEqual(await page.locator(email).input_value(), "updated@example.org")
                with self.assertRaises(HTTPException):
                    await sessions.edit("job", "version", *edit)
                with self.assertRaises(HTTPException):
                    await sessions.edit("job", "version", key, "", "x")
                with self.assertRaises(HTTPException):
                    await sessions.show("job", "wrong")
                self.assertTrue((await sessions.show("job", "version"))["shown"])
                self.assertFalse(await page.locator("[type=checkbox]").is_checked())
                self.assertEqual(await page.locator("#cover_letter").input_value(), "")
                self.assertEqual(await page.locator("#"+key).evaluate("async e=>await e.files[0].text()"),
                                 "%PDF-synthetic")
                from backend.preparation import install_submit_guard
                sessions.guards["job"] = await install_submit_guard(page)
                sessions.active["job"] = browser
                event = "()=>document.querySelector('form').dispatchEvent(new Event('submit',{cancelable:true}))"
                self.assertFalse(await page.evaluate(event))
                with self.assertRaises(HTTPException):
                    await sessions.take_control(None, "job", "wrong")
                with patch("backend.preparation.packet", return_value=gate.item), patch("backend.preparation.record") as audit:
                    result = await sessions.take_control(None, "job", "version")
                    self.assertTrue(result["manual"])
                    self.assertEqual(audit.call_args.args[-1], "manual_control")
                self.assertTrue(await page.evaluate(event))
                self.assertEqual(await page.locator(email).input_value(), "updated@example.org")
                self.assertEqual((await sessions.frame("job", "version"))["status"], "unavailable")
                with self.assertRaises(HTTPException):
                    await sessions.take_control(None, "job", "version")
                with self.assertRaises(HTTPException):
                    await sessions.edit("job", "version", *edit)
                await page.close()
            await browser.close()

class PacketTests(TestCase):
    def test_job_specific_version_and_checksum(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from sqlalchemy import insert, update
        from backend import opportunities as db
        from backend.database import CareerStore
        from backend.preparation import packet
        from backend.apply import archive, sha256
        with TemporaryDirectory() as directory:
            career = CareerStore(Path(directory), "")
            career.initialize()
            try:
                state = SimpleNamespace(career=career, resume_store=SimpleNamespace(active=lambda: {"id": "base"}))
                career.save_setting("contact:base", dict(resume_id="base", email="test@example.org"))
                data = b"%PDF-synthetic"
                job = dict(sample("ashby").job, key="job", company="Sample", req="", verified=True)
                with career.engine.begin() as conn:
                    conn.execute(insert(db.imports).values(id="job", created="1", payload=job))
                    archive(conn, "job", dict(id="approved", created="2", job="job",
                            checksums={"pdf": sha256(data).hexdigest()}), {"pdf": data})
                self.assertEqual(packet(state, "job", "approved").pdf, data)
                with self.assertRaises(HTTPException):
                    packet(state, "job", "stale")
                with career.engine.begin() as conn:
                    conn.execute(update(db.artifacts).values(payload="YWJj"))
                with self.assertRaises(HTTPException):
                    packet(state, "job", "approved")
            finally:
                career.close()
