"""ONB-001/002, UX-009/010 and JOB-015. No external access or personal data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import io
import sqlite3
import zipfile

from fastapi.testclient import TestClient
from backend.config import Settings
from backend.main import create_app
from backend.workspace import published_jobs


def document():
    stream = io.BytesIO()
    lines = ["Example Tester", "test@example.invalid", "+1 555 010 0000"]
    paragraphs = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml",
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         f"<w:body>{paragraphs}</w:body></w:document>")
    return stream.getvalue()


class WorkspaceTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.settings = Settings(self.root)

    def client(self):
        return TestClient(create_app(self.settings), headers={"origin": "http://testserver"})

    def test_resume_review_and_restart(self):
        with self.client() as client:
            self.assertEqual(client.get("/api/setup").json()["home"], "models")
            self.assertFalse(client.post("/api/model/offline").json()["connected"])
            self.assertEqual(client.get("/api/setup").json()["home"], "resume")
            self.assertEqual(client.get("/api/contact").status_code, 409)
            files = {"file": ("test.docx", document())}
            client.post("/api/resumes/base", files=files).raise_for_status()
            draft = client.get("/api/contact").json()
            self.assertFalse(draft["reviewed"])
            self.assertEqual(draft["name"], "Example Tester")
            self.assertEqual(draft["email"], "test@example.invalid")
            self.assertEqual(draft["phone"], "+1 555 010 0000")
            self.assertEqual(client.get("/api/setup").json()["home"], "resume")
            review = {"resume_id": draft["resume_id"], "name": "Corrected"}
            self.assertEqual(client.put("/api/contact", json=review).json()["home"], "apply")
        with self.client() as client:
            self.assertEqual(client.get("/api/setup").json()["home"], "apply")
            self.assertEqual(client.get("/api/contact").json()["name"], "Corrected")
            client.post("/api/resumes/base", files=files).raise_for_status()
            self.assertEqual(client.put("/api/contact", json=review).status_code, 409)
            self.assertEqual(client.get("/api/setup").json()["home"], "resume")

    def test_legal_and_preferred_names(self):
        with self.client() as client:
            client.post("/api/resumes/base", files={"file": ("test.docx", document())}).raise_for_status()
            draft = client.get("/api/contact").json()
            self.assertEqual(draft["preferred_name"], "")
            old = {"resume_id": draft["resume_id"], "name": "Example Tester"}
            client.app.state.career.save_setting("contact:" + old["resume_id"], old)
            legacy = client.get("/api/contact").json()
            self.assertEqual((legacy["name"], legacy["preferred_name"]), ("Example Tester", ""))
            client.put("/api/contact", json=dict(old, preferred_name="Sample")).raise_for_status()
        with self.client() as client:
            client.put("/api/contact", json=old).raise_for_status()
            saved = client.get("/api/contact").json()
            self.assertEqual((saved["name"], saved["preferred_name"]), ("Example Tester", "Sample"))
            client.put("/api/contact", json=dict(old, preferred_name="")).raise_for_status()
            self.assertEqual(client.get("/api/contact").json()["preferred_name"], "")

    @patch("backend.model_setup.catalog", return_value={"gpt-test": "Synthetic"})
    def test_connection_is_session_only(self, catalog):
        with self.client() as client:
            choice = client.post("/api/model/key", json={"provider": "openai", "key": "synthetic"}).json()
            self.assertFalse(client.get("/api/status").json()["connected"])
            client.post("/api/model/select", json={"model": "gpt-test", "connection": choice["connection"]}).raise_for_status()
            self.assertTrue(client.get("/api/status").json()["connected"])
            self.assertEqual(client.get("/api/setup").json()["home"], "resume")
        with self.client() as client:
            state = client.get("/api/setup").json()
            self.assertEqual(state["home"], "resume")
            self.assertFalse(state["status"]["connected"])
            self.assertNotIn("synthetic", str(state))

    def test_v1_upgrade_preserves_preferences(self):
        db = sqlite3.connect(self.root / "career.sqlite3")
        try:
            db.executescript("""
                CREATE TABLE hqm_schema(id integer primary key, version integer);
                INSERT INTO hqm_schema VALUES(1,1);
                CREATE TABLE hqm_profile(id integer primary key, payload json);
                INSERT INTO hqm_profile VALUES(1,'{"target_roles":["Tester"]}');
            """)
            with self.client() as client:
                self.assertEqual(client.get("/api/profile").json()["target_roles"], ["Tester"])
                self.assertEqual(db.execute("select version from hqm_schema").fetchone(), (2,))
        finally:
            db.close()

    @patch("backend.workspace.published_jobs")
    def test_discovery_history_and_failure(self, fetch):
        with self.client() as client:
            self.assertEqual(client.post("/api/discovery").json()["jobs"], [])
            fetch.assert_not_called()
            self.assertEqual(client.put("/api/discovery/board", json={"token": "../other"}).status_code, 422)
            client.put("/api/discovery/board", json={"token": "example"}).raise_for_status()
            fetch.return_value = [{"id": "1", "title": "Role"}, {"id": "2", "title": "Role"}]
            result = client.post("/api/discovery").json()
            self.assertTrue(all(item["new"] for item in result["jobs"]))
            self.assertEqual(client.post("/api/discovery").json(), result)
            fetch.assert_called_once_with("example")
        with self.client() as client:
            fetch.return_value = [{"id": "1", "title": "Role"}, {"id": "3", "title": "Other"}]
            jobs = client.post("/api/discovery").json()["jobs"]
            self.assertEqual([(j["id"], j["new"]) for j in jobs], [("3", True), ("1", False)])
        with self.client() as client:
            fetch.side_effect = ValueError("private")
            self.assertEqual(client.post("/api/discovery").status_code, 503)
            client.put("/api/discovery/board", json={"token": None}).raise_for_status()
            self.assertIsNone(client.get("/api/setup").json()["board"])

    @patch("backend.workspace.httpx.stream")
    def test_link_validation_and_duplicates(self, stream):
        response = stream.return_value.__enter__.return_value
        response.iter_bytes.return_value = [b'{"jobs":[{"id":1,"title":"One"},{"id":1,"title":"One",'
                b'"absolute_url":"https://job-boards.greenhouse.io/example/jobs/1?foo=1"},'
                b'{"id":2,"title":"Two","absolute_url":"https://example.invalid/"}]}']
        jobs = published_jobs("example")
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0]["url"], "https://job-boards.greenhouse.io/example/jobs/1")
        self.assertIsNone(jobs[1]["url"])
