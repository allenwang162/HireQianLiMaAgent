import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient


class ResumeApiTests(unittest.TestCase):
    def test_upload_and_active_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"PRIVATE_DATA_DIR": tmp}):
                from backend import main
                from backend.resume_store import ResumeStore
                with patch.object(main, "store", ResumeStore(Path(tmp))):
                    with TestClient(main.app) as client:
                        self.assertEqual(client.get("/").status_code, 200)
                        self.assertIsNone(client.get("/api/resumes/active").json())
                        result = client.post("/api/resumes/base", files={"file": ("resume.pdf", b"%PDF-test", "application/pdf")})
                        self.assertEqual(result.status_code, 201)
                        self.assertEqual(client.get("/api/resumes/active").json()["id"], result.json()["id"])
                        denied = client.post("/api/resumes/base", headers={"Origin": "https://untrusted.example"}, files={"file": ("resume.pdf", b"%PDF-test", "application/pdf")})
                        self.assertEqual(denied.status_code, 403)
                        invalid = client.post("/api/resumes/base", files={"file": ("bad.pdf", b"bad", "application/pdf")})
                        self.assertEqual(invalid.status_code, 400)


if __name__ == "__main__":
    unittest.main()
