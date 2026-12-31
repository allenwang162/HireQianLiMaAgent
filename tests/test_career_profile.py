"""RES-018/019. Synthetic career evidence only."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend.career_profile import Citation, Proposal, stage_comparison
from backend.main import Settings, create_app
from backend.tailoring import plan


def document(*lines):
    file = BytesIO()
    pdf = Canvas(file)
    for i, line in enumerate(lines):
        pdf.drawString(30, 740 - 30*i, line)
    pdf.save()
    return file.getvalue()


class CareerProfileTests(TestCase):
    def setUp(self):
        self.settings = Settings(Path(self.enterContext(TemporaryDirectory())))

    def client(self):
        return TestClient(create_app(self.settings), headers={"origin": "http://testserver"})

    def test_compare_review_restart_and_replacement(self):
        with self.client() as client:
            state = client.app.state
            original = document("Candidate", "test@example.invalid", "Professional Experience",
                                "Example | 2020 to Present", "Engineer", "Built testing tools.")
            base = state.resume_store.upload("original.pdf", original)
            docs = {"A": document("Led the testing team."), "B": document("Led testing.")}
            item = Proposal(text="I led the testing team at Example.", scope="Example",
                            classification="conflict", baseline=[5], category="experience",
                            references=[Citation(document="A", page=1, quote="Led the testing team"),
                                        Citation(document="B", page=1, quote="Led testing")])
            self.assertEqual(stage_comparison(state, base["id"], docs, [item, item]), 1)
            profile = client.get("/api/chat/career").json()
            self.assertEqual(profile["roles"][0]["title"], "Engineer")
            self.assertNotIn("test@example.invalid", str(profile))
            self.assertEqual(profile["approved"], [])
            job = dict(title="Engineer", description="Test tools")
            self.assertEqual(plan(state, job)["facts"], [])
            record, = profile["pending"]
            self.assertEqual(len(record["source"]["references"]), 2)
            path = "/api/facts/"+record["record_id"]+"/review"
            correction = "I supported testing at Example."
            change = dict(expected_revision=1, decision="approved", correction=correction)
            client.post(path, json=change).raise_for_status()
            self.assertEqual(client.post(path, json=change).status_code, 409)
            self.assertEqual(stage_comparison(state, base["id"], docs, [item]), 0)
            self.assertEqual(plan(state, job)["facts"][0]["payload"]["text"], correction)
            self.assertEqual(state.resume_store.active_document().read_bytes(), original)
        with self.client() as client:
            profile = client.get("/api/chat/career").json()
            self.assertEqual(profile["pending"], [])
            self.assertEqual(profile["approved"][0]["revision"], 2)
            client.app.state.resume_store.upload("next.pdf", document("Other", "Skills", "Testing"))
            self.assertEqual(client.get("/api/chat/career").json()["roles"], [])
            with self.assertRaises(ValueError):
                stage_comparison(client.app.state, base["id"], docs, [item])

    def test_bad_citation_rejects_entire_batch(self):
        with self.client() as client:
            state = client.app.state
            base = state.resume_store.upload("base.pdf", document("Candidate", "Skills", "Testing"))
            proposal = Proposal(text="Built tests", scope="Example",
                                references=[Citation(document="A", page=1, quote="Built tests")])
            wrong = proposal.model_copy(deep=True)
            wrong.references[0].page = 2
            with self.assertRaises(ValueError):
                stage_comparison(state, base["id"], {"A": document("Built tests")}, [proposal, wrong])
            self.assertEqual(state.career.records("fact"), [])

    def test_local_chat_proposals_require_owner_decision(self):
        with self.client() as client:
            url = "/api/chat/career"
            claim = dict(category="skill", text="I use Python.")
            first = client.post(url, json=claim).json()
            self.assertEqual(first["status"], "pending")
            self.assertEqual(client.post(url, json=claim).json()["record_id"], first["record_id"])
            self.assertEqual(client.get("/api/chat").json(), [])
            self.assertEqual(client.post(url, json=dict(claim, status="approved")).status_code, 422)
            self.assertEqual(client.post(url, json=dict(claim, text="test@example.invalid")).status_code, 422)
            client.post("/api/facts/"+first["record_id"]+"/review",
                        json=dict(expected_revision=1, decision="rejected")).raise_for_status()
            self.assertEqual(client.get(url).json()["pending"], [])
            self.assertEqual(client.get(url).json()["approved"], [])

    def test_fresh_offline_onboarding_and_restart(self):
        career = "/api/chat/career"
        with self.client() as client:
            self.assertEqual(client.get("/api/setup").json()["home"], "models")
            client.post("/api/model/offline").raise_for_status()
            self.assertEqual(client.get("/api/setup").json()["home"], "resume")
            file = document("Example Tester", "test@example.invalid", "Work Experience",
                            "North Labs 2021 to Present", "Product Designer",
                            "Created a toolkit for designers.", "Coordinated design reviews.",
                            "Studio | Designer | Jan 2017 - Dec 2020", "Designed workflows with Figma.",
                            "Skills: Prototyping, Figma", "Education", "BA Design")
            upload = client.post("/api/resumes/base", files={"file": ("original.pdf", file)}).json()
            draft = client.get("/api/contact").json()
            self.assertEqual((draft["role_count"], draft["question_count"]), (2, 3))
            self.assertIsNotNone(client.app.state.career.setting("career:v1:" + upload["id"]))
            review = dict(resume_id=upload["id"], name=draft["name"], email=draft["email"])
            self.assertEqual(client.put("/api/contact", json=review).json()["home"], "apply")
            profile = client.get(career).json()
            self.assertEqual([r["employer"] for r in profile["roles"]], ["North Labs", "Studio"])
            self.assertEqual(profile["roles"][1]["title"], "Designer")
            self.assertEqual(profile["roles"][1]["dates"], "Jan 2017 - Dec 2020")
            self.assertNotIn("test@example.invalid", str(profile))
            self.assertEqual([q["topic"] for q in profile["questions"]], ["tools", "scope", "impact"])
            self.assertEqual(profile["approved"], [])
            self.assertEqual(profile["pending"], [])
            q = profile["questions"][0]
            params = dict(resume_id=upload["id"], question_id=q["id"])
            path = career+"/clarify"
            for invalid in ({}, {"answer":"a@example.invalid"}, {"answer":"abc", "skip":True},
                            {"answer":"abc", "status":"approved"}):
                self.assertEqual(client.post(path, json=params | invalid).status_code, 422)
            result = client.post(path, json=dict(params, answer="I used Figma at North Labs."))
            result.raise_for_status()
            self.assertEqual(client.post(path, json=dict(params, skip=True)).status_code, 409)
            self.assertEqual(client.get("/api/chat").json(), [])
            self.assertEqual(client.get(career).json()["approved"], [])
        with self.client() as client:
            self.assertEqual(client.get("/api/setup").json()["home"], "apply")
            profile = client.get(career).json()
            record, = profile["pending"]
            self.assertEqual(record["source"]["question"], q)
            self.assertEqual(len(profile["questions"]), 2)
            client.post("/api/facts/"+record["record_id"]+"/review",
                        json=dict(expected_revision=1, decision="approved",
                                  correction="I built a Figma toolkit at North Labs.")).raise_for_status()
            params["question_id"] = profile["questions"][0]["id"]
            client.post(path, json=dict(params, skip=True)).raise_for_status()
            self.assertEqual(client.get("/api/contact").json()["question_count"], 1)
            params["question_id"] = profile["questions"][1]["id"]
        with self.client() as client:
            self.assertEqual(client.get("/api/contact").json()["question_count"], 1)
            self.assertEqual(client.get(career).json()["approved"][0]["payload"]["text"],
                             "I built a Figma toolkit at North Labs.")
            client.post("/api/resumes/base", files={"file": ("new.pdf", document(
                "Other", "Experience", "Example | 2010 to 2022", "Coordinator", "Managed programs."))}).raise_for_status()
            self.assertEqual(client.post(path, json=dict(params, answer="Stale")).status_code, 409)
            self.assertEqual(client.get(career).json()["questions"][0]["passage"]["employer"], "Example")

    def test_first_docx_without_headings_and_empty_profile(self):
        from test_recommendations import synthetic_resume
        with self.client() as client:
            client.post("/api/resumes/base", files={"file": ("first.docx", synthetic_resume())}).raise_for_status()
            profile = client.get("/api/chat/career").json()
            self.assertTrue(profile["questions"])
            self.assertNotIn("@", str(profile))
            self.assertEqual(profile["roles"], [])
            client.post("/api/resumes/base", files={"file": ("empty.pdf", document("Candidate"))}).raise_for_status()
            draft = client.get("/api/contact").json()
            self.assertTrue(draft["index_warning"])
            self.assertEqual(draft["question_count"], 0)

    def test_verified_role_links_are_versioned_and_scoped(self):
        from backend.resume_pipeline import draft_context, verify_edits, Writing
        from backend.tailoring import automatic_layout
        from backend.apply import Layout
        with self.client() as client:
            state = client.app.state
            job = dict(title="Engineer", description="Build tooling")
            pdf = document("Example Tester", "Experience", "North Labs 2020 to Present",
                           "Engineer", "- Built tooling.", "North Labs | 2015 to 2019",
                           "Developer", "- Maintained services.")
            base = state.resume_store.upload("resume.pdf", pdf)
            record = client.post("/api/chat/career", json=dict(text="Built tooling with Azure.")).json()
            path = "/api/facts/"+record["record_id"]+"/review"
            req = dict(expected_revision=1, decision="approved", role_link=dict(base=base["id"], index=3))
            self.assertEqual(client.post(path, json=req).status_code,409)
            req["role_link"]["index"] = 2
            client.post(path, json=req).raise_for_status()
            def context():
                d = plan(state,job)
                return draft_context(job,d,Layout(selection="test",**automatic_layout(d)))
            ctx = context()
            self.assertEqual(ctx["role_projects"],[dict(heading="b2",bullets=["b4"],projects=["h0"])])
            self.assertNotIn("h0",ctx["allowed_bullet_sources"]["b7"])
            def validate(key, text="Used Azure to build tooling."):
                writing = Writing(edits=[dict(id=key, text=text, sources=[key,"h0"], criterion=0)])
                return verify_edits(writing,ctx["evidence"],{key:"bullet"},[dict(quote="Build tooling")],ctx["role_projects"])
            self.assertIn("b4",validate("b4")[0])
            self.assertNotIn("b4", validate("b4", "Used Azure to build tooling without conflating projects.")[0])
            self.assertNotIn("b7",validate("b7")[0])
            ctx["evidence"]["h0"] = "I helped build Azure tooling."
            self.assertNotIn("b4",validate("b4")[0])
            ctx["evidence"]["h0"] = "I created AI-assisted Azure tooling."
            self.assertIn("b4",validate("b4")[0])
            state.resume_store.upload("new.pdf",pdf)
            self.assertEqual(context()["role_projects"],[])
            self.assertEqual(client.post(path,json=dict(req,expected_revision=2)).status_code,409)

    def test_legacy_scope_requires_unambiguous_employer_and_attribution(self):
        from backend.resume_pipeline import project_links
        evidence = {"b0":"Experience","b1":"Example Inc | 2020 to Present","b2":"• Built tools.",
                    "h0":"At Example, I created the monitoring service."}
        record = dict(status="approved", source=dict(type="comparison", owner_reviewed=True, scope="Example", resume_id="base"))
        def links():
            record["payload"] = dict(text=evidence["h0"])
            return project_links(dict(base="base"),evidence,{"b2":"bullet"},{"h0":record})
        self.assertEqual(links()[0]["projects"],["h0"])
        evidence["b3"]="Example Two | 2015 to 2019"
        self.assertEqual(links(),[])
        del evidence["b3"]
        evidence["h0"]="At Other, I built tools."
        self.assertEqual(links(),[])
