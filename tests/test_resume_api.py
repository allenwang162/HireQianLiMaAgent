import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


class ResumeApiTests(unittest.TestCase):
    def test_packaged_app_logo(self):
        from backend.main import create_app
        from backend.config import Settings
        from xml.etree import ElementTree
        with tempfile.TemporaryDirectory() as tmp, TestClient(create_app(Settings(Path(tmp)))) as client:
            page = client.get("/").text
            self.assertIn('rel="icon" href="/logo.svg"', page)
            self.assertIn('<img src="/sidebar.png" alt="HireQianLiMaAgent" width="1248" height="1696">', page)
            self.assertNotIn('HireQianLiMa</a>', page)
            sidebar = client.get("/sidebar.png")
            self.assertEqual(sidebar.headers["content-type"], "image/png")
            self.assertEqual(sidebar.content, (Path(__file__).resolve().parents[1] / "backend/ui/sidebar.png").read_bytes())
            response = client.get("/logo.svg")
            self.assertEqual(response.headers["content-type"], "image/svg+xml")
            image = ElementTree.fromstring(response.content).find("{http://www.w3.org/2000/svg}image")
            self.assertTrue(image.attrib["href"].startswith("data:image/png;base64,iVBORw0KGgo"))

    def test_upload_and_active_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            from backend.config import Settings
            from backend.main import create_app
            with TestClient(create_app(Settings(Path(tmp)))) as client:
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
