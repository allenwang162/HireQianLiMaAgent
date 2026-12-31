"""Phase 1 acceptance tests; synthetic data only. No model or telemetry network calls."""
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from backend.config import Settings
from backend.main import create_app
from backend.chat_workflow import openai_responder, metadata_trace
from backend.database import CareerStore


def docx():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml",
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         '<w:body><w:p><w:r><w:t>Synthetic architecture experience</w:t></w:r></w:p>'
                         '</w:body></w:document>')
    return out.getvalue()


def pdf():
    # Minimal synthetic, text-based PDF with correct xref offsets.
    stream = b"BT /F1 12 Tf 72 720 Td (Synthetic PDF evidence) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    data = b"%PDF-1.4\n"
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(f"{v:010d} 00000 n \n".encode() for v in offsets[1:])
    return data + f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = Settings(Path(self.tmp.name))

    def test_profile_facts_and_chat_persist(self):
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get("/api/status").json()["database"], "sqlite")
            self.assertEqual(client.put("/api/profile", json={"target_roles": ["Synthetic Architect"],
                                                              "locations": ["Test City"]}).status_code, 200)
            draft = client.post("/api/facts", json={"category": "skill", "text": "Synthetic skill"}).json()
            record_id = draft["record_id"]
            self.assertEqual(draft["status"], "pending")
            reply = client.post("/api/chat", json={"message": "What are my approved career facts?"}).json()["reply"]
            self.assertNotIn("Synthetic skill", reply)
            approved = client.post(f"/api/facts/{record_id}/review", json={"expected_revision": 1,
                                     "decision": "approved", "correction": "Verified synthetic skill"}).json()
            self.assertEqual(approved["revision"], 2)
            stale = client.post(f"/api/facts/{record_id}/review", json={"expected_revision": 1, "decision": "rejected"})
            self.assertEqual(stale.status_code, 409)
            history = client.get("/api/facts?history=true").json()
            self.assertEqual([v["revision"] for v in history], [2, 1])
            self.assertEqual(history[1]["payload"]["text"], "Synthetic skill")
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get("/api/profile").json()["target_roles"], ["Synthetic Architect"])
            self.assertEqual(client.get("/api/facts").json()[0]["status"], "approved")
            self.assertEqual(len(client.get("/api/chat").json()), 1)
            result = client.post("/api/chat", json={"message": "Show my career profile"})
            self.assertEqual(result.status_code, 200)
            self.assertIn("Verified synthetic skill", result.json()["reply"])
            self.assertIn("Synthetic Architect", result.json()["reply"])

    def test_extract_pending_and_deduplicate(self):
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.post("/api/facts/extract", json={}).status_code, 409)
            uploaded = client.post("/api/resumes/base", files={"file": ("test.docx", docx())}).json()
            result = client.post("/api/facts/extract", json={}).json()
            self.assertEqual(result["created"], 1)
            record = result["candidates"][0]
            self.assertEqual(record["status"], "pending")
            self.assertEqual(record["source"]["resume_id"], uploaded["id"])
            self.assertEqual(record["source"]["locator"], "paragraph 1")
            self.assertEqual(client.post("/api/facts/extract", json={}).json()["created"], 0)

    def test_pdf_extraction_and_explicit_approval(self):
        with TestClient(create_app(self.settings)) as client:
            uploaded = client.post("/api/resumes/base", files={"file": ("test.pdf", pdf())}).json()
            record = client.post("/api/facts/extract", json={}).json()["candidates"][0]
            self.assertEqual(record["source"]["resume_id"], uploaded["id"])
            self.assertEqual(record["source"]["locator"], "page 1")
            self.assertEqual(record["payload"]["text"], "Synthetic PDF evidence")
            self.assertEqual(record["status"], "pending")
            revised = client.post(f"/api/facts/{record['record_id']}/review",
                                  json={"expected_revision": 1, "decision": "approved",
                                        "correction": "Owner-reviewed PDF evidence"}).json()
            self.assertEqual(revised["status"], "approved")
            self.assertEqual(revised["source"]["original_text"], "Synthetic PDF evidence")

    def test_langsmith_client_payload_is_allowlisted(self):
        settings = Settings(Path(self.tmp.name), trace_enabled=True, langsmith_key="synthetic-key")
        with patch("backend.chat_workflow.Client") as mock:
            metadata_trace(settings, {"run_id": "0"*32, "mode": "offline", "status": "ok", "duration_ms": 12})
            kwargs = mock.return_value.create_run.call_args.kwargs
            self.assertEqual(kwargs["inputs"], {"mode": "offline"})
            self.assertEqual(kwargs["outputs"], {"status": "ok", "duration_ms": 12})
            self.assertTrue(mock.call_args.kwargs["omit_traced_runtime_info"])
            self.assertFalse(mock.call_args.kwargs["auto_batch_tracing"])

    def test_answer_bank_approval(self):
        with TestClient(create_app(self.settings)) as client:
            data = client.post("/api/answers", json={"question": "Example question?", "answer": "Synthetic answer",
                                                    "applicability": "Example roles"}).json()
            self.assertEqual(data["status"], "pending")
            approved = client.post(f"/api/answers/{data['record_id']}/review", json={"expected_revision": 1,
                                   "decision": "approved"}).json()
            self.assertEqual(approved["status"], "approved")
            self.assertTrue(approved["source"]["owner_reviewed"])
        with TestClient(create_app(self.settings)) as client:
            self.assertEqual(client.get("/api/answers").json()[0]["payload"]["answer"], "Synthetic answer")

    def test_no_implicit_model_or_trace_and_no_cross_origin(self):
        def fail(event):
            self.fail("Unexpected outbound telemetry")
        with patch.dict(os.environ, {"LANGSMITH_TRACING": "true", "LANGSMITH_API_KEY": "synthetic-placeholder"}):
            with TestClient(create_app(self.settings, trace_sink=fail)) as client:
                result = client.post("/api/chat", json={"message": "Apply for a job now"})
                self.assertIn("No application has been started", result.json()["reply"])
                self.assertFalse(client.get("/api/status").json()["metadata_tracing"])
                self.assertEqual(client.put("/api/profile", headers={"Origin": "https://invalid.example"}, json={}).status_code, 403)
                self.assertEqual(client.post("/api/chat", json={"message": "x"*4001}).status_code, 422)
                invalid = client.post("/api/chat", json={"message": "x", "unexpected": "synthetic-secret"})
                self.assertEqual(invalid.status_code, 422)
                self.assertNotIn("synthetic-secret", invalid.text)

    def test_metadata_only_trace_and_failure_no_turn(self):
        events = []
        settings = Settings(Path(self.tmp.name), trace_enabled=True, langsmith_key="test-placeholder")
        with TestClient(create_app(settings, responder=lambda *_: "Synthetic response", trace_sink=events.append)) as client:
            self.assertEqual(client.post("/api/chat", json={"message": "synthetic private text"}).status_code, 200)
        self.assertEqual(set(events[0]), {"run_id", "mode", "status", "duration_ms"})
        self.assertNotIn("synthetic private text", str(events))
        def broken(*args):
            raise RuntimeError("synthetic private error")
        with TestClient(create_app(settings, responder=broken, trace_sink=events.append)) as client:
            result = client.post("/api/chat", json={"message": "another synthetic message"})
            self.assertEqual(result.status_code, 503)
            self.assertNotIn("synthetic private error", result.text)
            self.assertEqual(len(client.get("/api/chat").json()), 1)
        self.assertEqual(events[-1]["status"], "error")

    def test_cloud_provider_requires_explicit_config(self):
        settings = Settings(Path(self.tmp.name), provider="openai")
        with TestClient(create_app(settings)) as client:
            self.assertFalse(client.get("/api/status").json()["chat_ready"])
            self.assertEqual(client.post("/api/chat", json={"message": "hello"}).status_code, 503)
            self.assertEqual(client.get("/api/chat").json(), [])
        with patch("langchain_openai.ChatOpenAI") as model:
            model.return_value.invoke.return_value.content = "Synthetic reply"
            for share in [False, True]:
                configuration = Settings(Path(self.tmp.name), provider="openai", model="synthetic-model",
                                         openai_key="synthetic-key", share_profile=share)
                openai_responder(configuration)("hello", [{"reply": "private prior chat"}], {"facts": ["private fact"]})
                sent = str(model.return_value.invoke.call_args.args)
                self.assertEqual("private fact" in sent, share)
                self.assertNotIn("private prior chat", sent)
            configuration = Settings(Path(self.tmp.name), provider="openai", model="synthetic-model",
                                     openai_key="synthetic-key", share_chat_history=True)
            openai_responder(configuration)("hello", [{"message": "earlier question", "reply": "private prior chat"}], {})
            self.assertIn("private prior chat", str(model.return_value.invoke.call_args.args))

    def test_configured_database_never_falls_back(self):
        with self.assertRaises(ValueError):
            CareerStore(Path(self.tmp.name), "sqlite:///not-permitted.sqlite")
        self.assertFalse((Path(self.tmp.name)/"career.sqlite3").exists())

    def test_unsupported_schema_fails_closed(self):
        import sqlite3
        db = Path(self.tmp.name)/"career.sqlite3"
        from contextlib import closing
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("CREATE TABLE hqm_schema (id integer primary key, version integer)")
            conn.execute("INSERT INTO hqm_schema VALUES(1,99)")
        store = CareerStore(Path(self.tmp.name))
        try:
            with self.assertRaises(RuntimeError):
                store.initialize()
        finally:
            store.close()

    @unittest.skipUnless(os.getenv("HQM_TEST_DATABASE_URL"), "Requires disposable PostgreSQL test database")
    def test_postgres_roundtrip(self):
        url = os.environ["HQM_TEST_DATABASE_URL"]
        self.assertEqual(make_url(url).database, "hqm_phase1_test", "Use only a dedicated disposable database.")
        s = Settings(Path(self.tmp.name), database_url=url)
        with TestClient(create_app(s)) as client:
            self.assertEqual(client.get("/api/status").json()["database"], "postgresql")
            self.assertEqual(client.put("/api/profile", json={"target_roles": ["PG synthetic"]}).status_code, 200)
            rec = client.post("/api/facts", json={"text": "PG synthetic fact"}).json()
            self.assertEqual(client.post(f"/api/facts/{rec['record_id']}/review",
                                json={"expected_revision": 1, "decision": "approved"}).status_code, 200)
            self.assertEqual(client.post("/api/chat", json={"message": "profile"}).status_code, 200)
        with TestClient(create_app(s)) as client:
            self.assertEqual(client.get("/api/profile").json()["target_roles"], ["PG synthetic"])
            self.assertTrue(any(r["record_id"] == rec["record_id"] and r["status"] == "approved"
                                for r in client.get("/api/facts").json()))
            self.assertIn("PG synthetic", client.get("/api/chat").json()[-1]["reply"])
