"""APP-021. Synthetic profile and question fixtures only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import HTTPException

from backend import form_answers as fa
from backend.database import CareerStore


class Answers(TestCase):
    def setUp(self):
        store = CareerStore(Path(self.enterContext(TemporaryDirectory())))
        store.initialize()
        self.addCleanup(store.close)
        self.state = SimpleNamespace(career=store, resume_store=SimpleNamespace(active_document=lambda: None))
        self.item = SimpleNamespace(contact={"name": "Example Candidate"},
                                    job=dict(board="ashby:example", id="one", title="Developer",
                                             description="Build Python tools"))

    def test_memory_scope(self):
        for key, value in [("pronouns", "they"), ("github", fa.BLANK), ("motivation", "I enjoy tools.")]:
            fa.remember(self.state.career, self.item.job, key, value)
        first = fa.answers(self.state, self.item)
        self.assertEqual(first["first"], "Example")
        self.assertEqual(first["last"], "Candidate")
        self.assertIn("motivation", first)
        self.item.job["id"] = "two"
        other = fa.answers(self.state, self.item)
        self.assertNotIn("motivation", other)
        self.assertEqual(other["pronouns"], "they")
        self.assertEqual(other["github"], fa.BLANK)

    def test_limits(self):
        for key, value in [("github","https://github.com/org/repo"), ("linkedin","https://example.org/in/a"),
                           ("portfolio","https://user@example.org"), ("story","word "*151)]:
            with self.assertRaises(HTTPException):
                fa.validate(key, value)
        self.assertIsNone(fa.recognize("Consent to recording"))
        self.item.contact["name"] = "One Two Three"
        self.assertNotIn("first", fa.answers(self.state, self.item))

    @patch("backend.form_answers.candidates",return_value=[("github.com/synthetic-user", "header")])
    def test_links_without_automatic_story(self, _):
        self.assertEqual(fa.answers(self.state, self.item)["github"], "https://github.com/synthetic-user")
        self.assertNotIn("story", fa.answers(self.state, self.item))

    def test_answer_grounding(self):
        from backend.answer_drafts import validate, evidence
        import json
        facts = ["I built a test harness for three products."]
        raw = json.dumps(dict(answer="I built a test harness.", quotes=facts))
        self.assertEqual(validate(raw, facts, "quality")["quotes"], facts)
        for invalid in (raw.replace("harness.", "harness for 50 users."), raw.replace("three","four"),
                        raw.replace("harness.", "harness. Email me@test.invalid")):
            with self.assertRaises(ValueError):
                validate(invalid, facts, "quality")
        self.assertEqual(evidence(self.state, self.item, False), [])
        self.assertIsNone(fa.recognize("Interview Recording Consent"))
        for key in fa.WRITTEN:
            self.assertEqual(fa.recognize(fa.QUESTIONS[key]+" *"), key)


class ApprovalTests(IsolatedAsyncioTestCase):
    async def test_approval_before_fill_and_skip(self):
        from backend.preparation import Sessions
        sessions = Sessions()
        sessions.reviews["job"] = ("v", None, {})
        sessions.pending["job"] = {"pronouns": "a", "quality": "b"}
        with self.assertRaises(HTTPException) as exc:
            await sessions.answer(None, "job", "v", "quality", "Draft")
        self.assertEqual(exc.exception.status_code, 403)
        self.assertEqual(sessions.skip_question("job","v","quality")["question"]["field"],"pronouns")
