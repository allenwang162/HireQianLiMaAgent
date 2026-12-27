import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from backend.resume_store import ResumeStore


class ResumeStoreTests(unittest.TestCase):
    def test_versioning_and_active_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ResumeStore(Path(tmp))
            self.assertIsNone(store.active())
            first = store.upload("old.pdf", b"%PDF-test")
            original = store.active_document()
            second = store.upload("../new.pdf", b"%PDF-updated")
            self.assertNotEqual(first["id"], second["id"])
            self.assertEqual(store.active()["original_filename"], "new.pdf")
            self.assertEqual(store.active_document().read_bytes(), b"%PDF-updated")
            self.assertEqual(original.read_bytes(), b"%PDF-test")
            self.assertEqual(ResumeStore(Path(tmp)).active()["id"], second["id"])

    def test_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ResumeStore(Path(tmp))
            for name, data in [("x.exe", b"bad"), ("x.pdf", b"bad"), ("x.docx", b"bad"), ("x.pdf", b"")]:
                with self.assertRaises(ValueError):
                    store.upload(name, data)
            self.assertIsNone(store.active())

    def test_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            content = io.BytesIO()
            with zipfile.ZipFile(content, "w") as archive:
                archive.writestr("[Content_Types].xml", "<Types/>")
                archive.writestr("word/document.xml", "<document/>")
            store = ResumeStore(Path(tmp))
            self.assertEqual(store.upload("resume.docx", content.getvalue())["format"], "docx")


if __name__ == "__main__":
    unittest.main()
