import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from backend.config import Settings
from backend.main import create_app


class ActivityTests(TestCase):
    def test_history_redaction_and_retention(self):
        with TemporaryDirectory() as tmp:
            config = Settings(Path(tmp))
            app = create_app(config)
            with TestClient(app) as client:
                audit = app.state.activity
                client.post('/api/apply/resolution/private-thread/focus?token=private-token',
                            json={'password': 'private-password'})
                client.get('/private-url')
                audit.record("agent", "private-action", "private-value", "private-thread")
                browser = app.state.job_flow.browser
                page = object()
                browser.pages["private-thread"] = page
                browser.registration_event(page, "query")
                response = client.get('/api/activity')
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertNotIn("private-", response.text)
                rows = response.json()["events"]
                self.assertEqual(rows[0]["result"], "query")
                self.assertEqual(rows[0]["run"], rows[1]["run"])
                self.assertTrue(rows[0]["run"])
                self.assertIn("HTTP 403", [r["result"] for r in rows])
                self.assertIn("HTTP 404", [r["result"] for r in rows])
                browser.pages.clear()
                with patch.object(audit.engine, 'begin', side_effect=OperationalError(None, None, Exception())):
                    audit.record("agent", "continue", "received")
                self.assertEqual(audit.missed, 1)
            with TestClient(create_app(config)) as client:
                rows = client.get('/api/activity').json()['events']
                self.assertEqual([r['result'] for r in rows[:2]], ['started', 'stopped'])
                self.assertIn('query', [r['result'] for r in rows])
                with patch("backend.activity.LIMIT", 3):
                    for _ in range(4):
                        client.get('/missing')
                    self.assertEqual(len(client.get('/api/activity').json()['events']), 3)

    @skipUnless(os.getenv('HQM_BROWSER_TEST'), 'Requires Edge')
    def test_log_dialog(self):
        from playwright.sync_api import sync_playwright
        with TemporaryDirectory() as tmp, TestClient(create_app(Settings(Path(tmp)))) as client, sync_playwright() as pw:
            client.app.state.activity.record("browser", "registration", "frame", "test-run", level="warning")
            html = client.get('/').text
            data = client.get('/api/activity').json()
            browser = pw.chromium.launch(channel='msedge', headless=True)
            page = browser.new_page()
            page.route('**/*', lambda r: r.fulfill(content_type="text/html", body=html)
                       if r.request.url == 'http://localhost/' else r.fulfill(json=data)
                       if r.request.url.endswith('/api/activity') else r.fulfill(json={}))
            page.goto('http://localhost/')
            page.locator('#more-tools summary').click(timeout=3000)
            page.locator('#activity-open').click(timeout=3000)
            page.locator('#activity-source').select_option('browser')
            page.locator('#activity-search').fill('frame')
            page.locator('#activity-rows tr').wait_for(timeout=3000)
            with page.expect_download(timeout=3000) as download:
                page.locator('#activity-export').click()
            self.assertEqual(json.loads(download.value.path().read_text()), [data['events'][0]])
            browser.close()
