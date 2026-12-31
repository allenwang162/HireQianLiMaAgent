"""UX-015, MEM-020. Synthetic data only."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, IsolatedAsyncioTestCase, skipUnless
from unittest.mock import Mock

from fastapi.testclient import TestClient
from playwright.async_api import async_playwright

from backend.config import Settings
from backend.main import create_app
from backend.salary import annual_range, watch_salary
from test_workspace import document


class AssistantTests(TestCase):
    def test_memory_and_checkpoint(self):
        root = self.enterContext(TemporaryDirectory())
        settings = Settings(Path(root))
        origin = {"origin": "http://testserver"}
        path = "/api/apply/agent/"
        with TestClient(create_app(settings), headers=origin) as c:
            c.put("/api/profile", json={"industries": ["Education"]}).raise_for_status()
            payload = dict(value="200k-220k", expected="")
            c.put(path+"compensation", json=payload).raise_for_status()
            self.assertEqual(c.put(path+"compensation", json=payload).status_code, 409)
            self.assertEqual(c.get("/api/profile").json()["industries"], ["Education"])
            base = c.post("/api/resumes/base", files={"file": ("test.docx", document())}).json()["id"]
            job = dict(url="https://example.org/jobs/1", title="Tester", company="Example",
                       description="Test software with synthetic inputs.")
            key = c.post("/api/apply", json=job).json()["key"]
            self.assertEqual(c.post(path+key+"/inspect", json={}).status_code, 409)
            c.put(path+"state", json=dict(base=base, key=key)).raise_for_status()
        with TestClient(create_app(settings), headers=origin) as c:
            saved = c.get(path+"state").json()
            self.assertEqual(saved["salary"], "$200,000 to $220,000")
            self.assertEqual(saved["focus"]["key"], key)
            self.assertIsNone(c.get("/api/apply").json()[0]["prepare_version"])
            c.post("/api/resumes/base", files={"file": ("new.docx", document())}).raise_for_status()
            self.assertIsNone(c.get(path+"state").json()["focus"])

    def test_bounds(self):
        self.assertEqual(annual_range("USD 110,000–120,000 year"), "$110,000 to $120,000")
        for value in ("100k-90k", "50-80 hourly", "100k-120k OTE", "100k-120k CAD", "yes"):
            self.assertIsNone(annual_range(value))


@skipUnless(os.environ.get("HQM_BROWSER_TEST"), "opt-in local Edge test")
class BrowserMemoryTests(IsolatedAsyncioTestCase):
    async def test_only_owner_edits(self):
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="msedge")
            page = await browser.new_page()
            await page.set_content('<label>Desired annual base salary range (USD)<input></label>')
            store = Mock()
            store.get_profile.return_value.compensation = ""
            await watch_salary(page, store)
            await page.evaluate("""()=>{
              const f=document.querySelector('input');
              f.value='100k-150k';
              f.dispatchEvent(new Event('input'));f.dispatchEvent(new Event('change'));
            }""")
            store.change_salary.assert_not_called()
            await page.fill("input", "200k-220k")
            await page.press("input", "Tab")
            await page.wait_for_timeout(150)
            store.change_salary.assert_called_once_with("", "$200,000 to $220,000")
            await browser.close()
