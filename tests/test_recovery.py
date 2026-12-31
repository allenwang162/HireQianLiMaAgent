"""LLM-004 / ONB-006. No real Keychain, cloud credentials or model requests."""
from contextlib import nullcontext
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.keychain import KeychainUnavailable
from backend.main import create_app
from backend.model_setup import PLAN
from test_recommendations import synthetic_resume, response


class FakeVault:
    available = True
    denied = False

    def __init__(self):
        self.items = {}

    def transaction(self):
        return nullcontext()

    def read(self, account):
        if self.denied:
            raise KeychainUnavailable
        return copy.deepcopy(self.items.get(account))

    def write(self, account, value):
        if self.denied:
            raise KeychainUnavailable
        self.items[account] = copy.deepcopy(value)

    def delete(self, account):
        if self.denied:
            raise KeychainUnavailable
        self.items.pop(account, None)


class RecoveryTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.vault = FakeVault()
        self.enterContext(patch("backend.model_setup.MacKeychain", return_value=self.vault))
        self.catalog = self.enterContext(patch("backend.model_setup.catalog", return_value={"test": "Demo"}))
        self.generate = self.enterContext(patch("backend.recommendations.generate", return_value=json.dumps(response())))
        self.post = self.enterContext(patch("backend.model_setup.httpx.post"))

    def app(self):
        return TestClient(create_app(Settings(self.root)), headers={"origin": "http://testserver"})

    def connect(self, client, provider="openai", model="test", remember=True):
        stage = client.post("/api/model/key", json={"provider": provider, "key": "synthetic-key-value"}).json()
        return client.post("/api/model/select", json=dict(connection=stage["connection"], model=model, remember=remember))

    def upload(self, client, queue=False):
        data = {}
        if queue:
            data = {"analysis_session": client.get("/api/status").json()["session"], "queue_offline": "true"}
        result = client.post("/api/resumes/base", files={"file": ("test.docx", synthetic_resume())}, data=data)
        result.raise_for_status()
        return result.json()["id"]

    def test_dashboard_recovery_controls_and_single_document(self):
        with self.app() as client:
            page = client.get("/").text
            self.assertEqual(page.count("<!doctype html>"), 1)
            self.assertEqual(page.count('id="recovery"'), 1)
            self.assertIn("Remember this connection in macOS Keychain", page)
            self.assertIn("Cancel pending analysis", page)

    def test_explicit_analysis_at_activation(self):
        with self.app() as client:
            resume = self.upload(client)
            stage = client.post("/api/model/key", json={"provider":"openai", "key":"synthetic"}).json()
            choice = dict(connection=stage["connection"], model="test", remember=True,
                          analysis=dict(provider="openai", model="test", resume_id=resume, share_excerpts=True))
            client.post("/api/model/select", json=choice).raise_for_status()
            self.assertEqual(client.get("/api/contact").json()["suggestions"]["resume_id"], resume)
        with self.app():
            self.generate.assert_called_once()

    def test_restore_and_forget(self):
        with self.app() as client:
            result = self.connect(client, "anthropic")
            self.assertTrue(result.json()["remembered"])
            self.assertNotIn("synthetic-key-value", result.text)
        self.assertNotIn(b"synthetic-key-value", (self.root / "career.sqlite3").read_bytes())
        with self.app() as client:
            status = client.get("/api/status").json()
            self.assertTrue(status["connected"])
            self.assertEqual(status["provider"], "anthropic")
            client.post("/api/model/offline").raise_for_status()
            self.assertFalse(self.vault.items)
        with self.app() as client:
            self.assertFalse(client.get("/api/status").json()["remembered"])

    def test_locked_keychain_and_pending_analysis(self):
        with self.app() as client:
            self.connect(client).raise_for_status()
        self.vault.denied = True
        with self.app() as client:
            status = client.get("/api/status").json()
            self.assertIn("Unlock", status["connection_issue"])
            self.assertFalse(status["connected"])
            resume = self.upload(client, True)
            self.generate.assert_not_called()
            self.vault.denied = False
            client.post("/api/model/restore").raise_for_status()
            self.assertEqual(client.get("/api/contact").json()["suggestions"]["resume_id"], resume)
            self.assertIsNone(client.get("/api/setup").json()["analysis"])
            client.post("/api/model/restore").raise_for_status()
        with self.app() as client:
            self.generate.assert_called_once()
            self.assertIsNone(client.get("/api/setup").json()["analysis"])

    def test_scope_and_no_replay(self):
        with self.app() as client:
            self.connect(client).raise_for_status()
            self.upload(client, True)
            self.connect(client, "anthropic").raise_for_status()
            self.generate.assert_not_called()
            self.generate.side_effect = httpx.ReadTimeout("private")
            self.connect(client).raise_for_status()
            work = client.get("/api/setup").json()["analysis"]
            self.assertEqual(work["state"], "failed")
            self.assertNotIn("private", work["message"])
        with self.app() as client:
            self.generate.assert_called_once()
            self.upload(client, True)
            self.upload(client)
            self.connect(client).raise_for_status()
            self.generate.assert_called_once()

    def test_auth_failure_reconnect_once(self):
        with self.app() as client:
            status = self.connect(client).json()
            resume = self.upload(client)
            self.generate.side_effect = httpx.HTTPStatusError("private", request=httpx.Request("GET","https://example.invalid"),
                                                             response=httpx.Response(401))
            result = client.post("/api/recommendations", json=dict(share_excerpts=True, session=status["session"], resume_id=resume))
            self.assertEqual(result.status_code, 409)
            self.assertEqual(client.get("/api/setup").json()["analysis"]["state"], "waiting")
            self.generate.side_effect = None
            self.connect(client).raise_for_status()
            self.assertIsNotNone(client.get("/api/contact").json()["suggestions"])
            self.assertEqual(self.generate.call_count, 2)

    def test_cancel_and_failed_write(self):
        with self.app() as client:
            self.vault.denied = True
            self.assertEqual(self.connect(client).status_code, 503)
            self.assertFalse(client.get("/api/status").json()["connected"])
            self.vault.denied = False
            self.connect(client).raise_for_status()
            self.upload(client, True)
            client.post("/api/recommendations/cancel").raise_for_status()
        with self.app():
            self.generate.assert_not_called()

    def test_rotate_chatgpt_token_before_restore(self):
        with self.app() as client:
            models = client.app.state.models
            reg = dict(host="host", client="issued", subject="synthetic")
            models.registration.write_text(json.dumps(reg))
            stage = models.stage("chatgpt", "synthetic-old", time.time()+400, dict(reg, refresh="synthetic-refresh"))
            client.post("/api/model/select", json=dict(connection=stage["connection"], model="test", remember=True)).raise_for_status()
            account = models.account
            self.vault.items[account]["expires"] = time.time()-1
        self.post.return_value.raise_for_status.return_value.json.return_value = dict(
            scope=PLAN, access_token="synthetic-new", refresh_token="rotated", expires_in=3600)
        with self.app() as client:
            self.assertTrue(client.get("/api/status").json()["connected"])
            self.assertEqual(self.vault.items[account]["refresh"], "rotated")
            self.catalog.assert_called_with("chatgpt", "synthetic-new")
            self.assertEqual(self.post.call_args.kwargs["data"]["grant_type"], "refresh_token")
        with self.app():
            self.post.assert_called_once()
