"""LLM-001–003. Local, synthetic provider and OAuth responses only."""
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.model_setup import AUTH, PLAN, check_identity


class ModelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.client = self.enterContext(TestClient(create_app(Settings(self.root))))
        self.client.headers["origin"] = "http://testserver"
        self.get = self.enterContext(patch("httpx.get"))
        self.post = self.enterContext(patch("httpx.post"))

    def status(self):
        return self.client.get("/api/status").json()

    def stage(self, provider, model):
        self.get.return_value.raise_for_status.return_value.json.return_value = {"data": [{"id": model}]}
        response = self.client.post("/api/model/key", json={"provider": provider, "key": "synthetic-value"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("synthetic-value", response.text)
        return {"connection": response.json()["connection"], "model": model}

    def test_claude_switch_and_offline(self):
        before = self.status()
        choice = self.stage("anthropic", "claude-test")
        self.assertEqual(before, self.status())
        self.assertEqual(self.client.post("/api/model/select", json={**choice, "model": "other"}).status_code, 409)
        selected = self.client.post("/api/model/select", json=choice).json()
        self.assertEqual(selected["provider"], "anthropic")
        self.assertNotIn("synthetic-value", str(selected))
        self.assertEqual(self.client.post("/api/chat", json={"message": "old", "session": before["session"]}).status_code, 409)
        self.post.assert_not_called()
        self.post.return_value.raise_for_status.return_value.json.return_value = {
            "stop_reason": "end_turn", "content": [{"type": "text", "text": "synthetic reply"}]}
        response = self.client.post("/api/chat", json={"message": "test", "session": selected["session"]})
        self.assertEqual(response.json()["mode"], "anthropic")
        self.assertEqual(self.post.call_args.kwargs["json"]["messages"], [{"role": "user", "content": "test"}])
        self.assertEqual(self.client.post("/api/model/offline").json()["provider"], "offline")
        self.assertEqual(self.client.post("/api/model/select", json=choice).status_code, 409)

    def test_key_failure_and_origin(self):
        data = {"provider": "openai", "key": "synthetic-value"}
        self.assertEqual(self.client.post("/api/model/key", json=data, headers={"origin": "https://example.org"}).status_code, 403)
        self.get.assert_not_called()
        self.get.side_effect = RuntimeError("synthetic-value")
        response = self.client.post("/api/model/key", json=data)
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("synthetic-value", response.text)
        self.assertEqual(self.status()["provider"], "offline")

    def test_openai_key_and_restart(self):
        choice = self.stage("openai", "gpt-test")
        s = self.client.post("/api/model/select", json=choice).json()
        with patch("langchain_openai.ChatOpenAI") as model:
            model.return_value.invoke.return_value.content = "OK"
            result = self.client.post("/api/chat", json={"session": s["session"], "message": "test"})
            self.assertEqual(result.json()["reply"], "OK")
            self.assertEqual(model.call_args.kwargs["model"], "gpt-test")
        with TestClient(create_app(Settings(self.root))) as client:
            self.assertEqual(client.get("/api/status").json()["provider"], "offline")

    def begin(self):
        url = self.client.post("/api/model/login").json()["url"]
        self.assertTrue(url.startswith(AUTH + "/api/accounts/authorize?"))
        return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}

    def callback(self, state):
        return self.client.get("/auth/callback", params=dict(state=state, code="example", client_id="issued"),
                               follow_redirects=False).headers["location"]

    @patch("backend.model_setup.check_identity", return_value="synthetic-subject")
    def test_sign_in_and_stream(self, identity):
        start = self.begin()
        self.assertEqual(start["code_challenge_method"], "S256")
        self.assertEqual(self.callback("wrong"), "/?setup=failed")
        self.post.assert_not_called()
        tokens = dict(scope=PLAN, access_token="sample-token", id_token="example", expires_in=300)
        self.post.return_value.raise_for_status.return_value.json.return_value = tokens
        self.get.return_value.raise_for_status.return_value.json.return_value = {
            "models": [dict(slug="example", display_name="Example", visibility="list")]}
        self.assertEqual(self.callback(start["state"]), "/?setup=choose")
        identity.assert_called_once_with("example", "issued", start["nonce"])
        self.assertEqual(self.callback(start["state"]), "/?setup=failed")
        self.assertNotIn("sample-token", (self.root / "chatgpt-registration.json").read_text())
        choices = self.client.get("/api/model/choices").json()
        choice = {"model": "example", "connection": choices["connection"]}
        s = self.client.post("/api/model/select", json=choice).json()
        with patch("openai.OpenAI") as sdk:
            create = sdk.return_value.__enter__.return_value.responses.create
            create.return_value.__enter__.return_value = [
                SimpleNamespace(type="response.completed", response=SimpleNamespace(output_text="done"))]
            data = {"session": s["session"], "message": "test"}
            self.assertEqual(self.client.post("/api/chat", json=data).json()["reply"], "done")
            self.assertFalse(create.call_args.kwargs["store"])
            create.return_value.__enter__.return_value = []
            self.assertEqual(self.client.post("/api/chat", json=data).status_code, 503)
            self.assertEqual(len(self.client.get("/api/chat").json()), 1)
        second = self.begin()
        self.assertEqual(second["client_id"], "issued")
        self.assertEqual(second["ext_agent_host_id"], start["ext_agent_host_id"])
        tokens["scope"] = "openid"
        self.assertEqual(self.callback(second["state"]), "/?setup=failed")
        self.assertEqual(self.status(), dict(s, connected=False))

    def test_identity(self):
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key(), as_dict=True)
        self.get.return_value.raise_for_status.return_value.json.return_value = {"keys": [dict(public, kid="test")]}
        claims = dict(iss=AUTH, aud="example", sub="subject", nonce="random", exp=time.time()+90)
        token = jwt.encode(claims, private, algorithm="RS256", headers={"kid": "test"})
        self.assertEqual(check_identity(token, "example", "random"), "subject")
        with self.assertRaises(ValueError):
            check_identity(token, "example", "wrong")
        with self.assertRaises(jwt.InvalidAudienceError):
            check_identity(token, "other", "random")
