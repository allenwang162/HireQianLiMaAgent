"""ONB-003/004 synthetic review, generation, isolation and failure contracts."""
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.recommendations import CODES, validate_result


def synthetic_resume(replacement=False):
    out = BytesIO()
    lines = ["Example Tester", "owner@example.invalid", "+1 555 010 0000",
             "Developed Python APIs and tested database integrations for retail systems.",
             "Led software quality engineering, cloud infrastructure and automation."]
    if replacement:
        lines = ["Second Tester", "Preferred Name: Sample", "second@example.invalid", "+1 555 010 0001",
                 "Developed data pipelines and managed analytics dashboards for operations."]
    with ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml",
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         + "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
                         + "</w:document>")
    return out.getvalue()


def response():
    titles = ["Software Developer", "QA Engineer", "API Developer", "Cloud Engineer", "Test Analyst"]
    roles = [dict(title=title, line=1, market=None) for title in titles]
    roles[0]["market"] = CODES.index("15-1252.00") + 1
    return dict(roles=roles, industries=["Retail"], seniority="Senior")


class RecommendationsTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.settings = Settings(root, provider="openai", openai_key="synthetic", model="gpt-test",
                                 share_profile=True, share_chat_history=True)
        self.client = self.enterContext(TestClient(create_app(self.settings), headers={"origin": "http://testserver"}))
        self.call = self.enterContext(patch("langchain_openai.ChatOpenAI")).return_value.invoke
        self.call.return_value.content = json.dumps(response())
        self.upload()

    def upload(self):
        r = self.client.post("/api/resumes/base", files={"file": ("test.docx", synthetic_resume())})
        self.request = dict(resume_id=r.json()["id"], share_excerpts=True,
                            session=self.client.get("/api/status").json()["session"])

    def suggest(self, **changes):
        return self.client.post("/api/recommendations", json={**self.request, **changes})

    def test_suggestions_are_private_drafts_until_confirmed(self):
        self.client.put("/api/profile", json={"companies": ["Private choice"], "locations": ["Test City"]})
        result = self.suggest()
        self.assertEqual(result.status_code, 200, result.text)
        roles = result.json()["roles"]
        self.assertEqual(len(roles), 5)
        self.assertEqual(roles[0]["market"]["occupation"], "Software Developers")
        self.assertEqual(roles[0]["locator"], "paragraph 4")
        self.assertIn("Python", roles[0]["evidence"])
        self.assertEqual(self.client.get("/api/profile").json()["target_roles"], [])
        self.assertEqual(self.client.get("/api/chat").json(), [])
        self.assertEqual(self.client.get("/api/facts").json(), [])
        message = self.call.call_args.args[0][-1][1]
        for private in ("@example", "555", "Example Tester", "Private choice", "Test City"):
            self.assertNotIn(private, str(json.loads(message)["resume"]))
        self.assertEqual(self.suggest().json(), result.json())
        self.call.assert_called_once()
        with TestClient(create_app(self.settings)) as other:
            self.assertEqual(other.get("/api/contact").json()["suggestions"], result.json())
        changes = dict(target_roles=["Edited role"], industries=["Retail"], seniority="Senior")
        review = dict(resume_id=self.request["resume_id"], preferences=changes,
                      expected=dict(target_roles=[], industries=[]))
        saved = self.client.put("/api/contact", json=review)
        self.assertEqual(saved.status_code, 200, saved.text)
        profile = self.client.get("/api/profile").json()
        self.assertEqual(profile["target_roles"], ["Edited role"])
        self.assertEqual(profile["companies"], ["Private choice"])
        self.assertEqual(profile["locations"], ["Test City"])
        self.assertEqual(self.client.put("/api/contact", json=review).status_code, 409)

    @patch("backend.workspace.published_jobs")
    def test_discovery_uses_confirmed_roles_only(self, jobs):
        jobs.return_value = [{"id": "1", "title": "Senior Software Developer"}]
        self.client.put("/api/discovery/board", json={"token": "sample"}).raise_for_status()
        self.suggest().raise_for_status()
        self.assertIsNone(self.client.post("/api/discovery").json()["jobs"][0]["target_role"])
        self.client.put("/api/profile", json={"target_roles": ["Software Developer"]}).raise_for_status()
        self.assertEqual(self.client.post("/api/discovery").json()["jobs"][0]["target_role"], "Software Developer")

    def test_replace_reextracts_and_keeps_prior_confirmation(self):
        old_id = self.request["resume_id"]
        self.suggest().raise_for_status()
        old = dict(resume_id=old_id, name="First Tester", preferred_name="First",
                   preferences=dict(target_roles=["Original role"], industries=["Retail"], seniority="Senior"),
                   expected=dict(target_roles=[], industries=[]))
        self.client.put("/api/contact", json=old).raise_for_status()
        failed = self.client.post("/api/resumes/base", files={"file": ("test.docx", b"invalid")})
        self.assertEqual(failed.status_code, 400)
        self.assertEqual(self.client.get("/api/contact").json()["name"], "First Tester")
        result = self.client.post("/api/resumes/base", files={"file": ("test.docx", synthetic_resume(True))})
        result.raise_for_status()
        uploaded = result.json()
        self.assertTrue(uploaded["replacement"])
        self.assertGreater(uploaded["evidence_count"], 0)
        self.assertEqual(self.client.post("/api/facts/extract").json()["created"], 0)
        facts = self.client.get("/api/facts").json()
        self.assertTrue(all(f["source"]["resume_id"] == uploaded["id"] and f["status"] == "pending" for f in facts))
        draft = self.client.get("/api/contact").json()
        self.assertFalse(draft["reviewed"])
        self.assertIsNone(draft["suggestions"])
        self.assertEqual(draft["name"], "Second Tester")
        self.assertEqual(draft["preferred_name"], "Sample")
        self.assertEqual(draft["email"], "second@example.invalid")
        self.assertEqual(draft["phone"], "+1 555 010 0001")
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.suggest().status_code, 409)
        self.request["resume_id"] = uploaded["id"]
        new = response()
        new["roles"][0]["title"] = "Data Engineer"
        self.call.return_value.content = json.dumps(new)
        updated = self.suggest().json()
        self.assertIn("data pipelines", updated["roles"][0]["evidence"])
        self.assertNotIn("Sample", self.call.call_args.args[0][-1][1])
        self.assertEqual(self.call.call_count, 2)
        self.assertEqual(self.client.get("/api/profile").json()["target_roles"], ["Original role"])
        self.assertEqual(self.client.get("/api/contact").json()["suggestions"], updated)
        self.assertEqual(self.client.app.state.career.setting("contact:" + old_id)["name"], "First Tester")

    def test_permission_and_stale_context(self):
        self.assertEqual(self.suggest(share_excerpts=False).status_code, 422)
        self.assertEqual(self.suggest(session="stale").status_code, 409)
        previous = self.request["resume_id"]
        self.upload()
        self.assertEqual(self.suggest(resume_id=previous).status_code, 409)
        self.client.post("/api/model/offline")
        self.assertEqual(self.suggest(session=self.client.get("/api/status").json()["session"]).status_code, 409)
        self.call.assert_not_called()

    def test_errors_do_not_block_local_import(self):
        self.call.return_value.content = "not json"
        self.assertEqual(self.suggest().status_code, 409)
        self.call.side_effect = RuntimeError("private input")
        result = self.suggest()
        self.assertEqual(result.status_code, 409)
        self.assertNotIn("private input", result.text)
        self.assertIsNone(self.client.get("/api/contact").json()["suggestions"])
        self.assertEqual(self.client.put("/api/contact", json={"resume_id": self.request["resume_id"]}).status_code, 200)

    def test_invalid_output_and_evidence(self):
        for change in ({"title": "SOFTWARE developer"}, {"line": 0}, {"market": 9999}, {"line": True}):
            data = response()
            data["roles"][1].update(change)
            with self.assertRaises(ValueError):
                validate_result(json.dumps(data), [("test", "page 1")])
        data = response()
        data["roles"].pop()
        with self.assertRaises(ValueError):
            validate_result(json.dumps(data), [("test", "page 1")])
        with patch("backend.recommendations.candidates", return_value=[]):
            self.assertEqual(self.suggest().status_code, 409)
        self.call.assert_not_called()

    def test_model_changed_during_generation(self):
        def switch(*args, **kwargs):
            self.client.app.state.models.activate()
            return type("Response", (), {"content": json.dumps(response())})()
        self.call.side_effect = switch
        self.assertEqual(self.suggest().status_code, 409)
        self.assertIsNone(self.client.get("/api/contact").json()["suggestions"])
