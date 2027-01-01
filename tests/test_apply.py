"""RES-004–009, RES-011, UX-013. Synthetic link and resume workflows."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient
from pypdf import PdfReader

from backend import opportunities as db
from backend.config import Settings
from backend.main import create_app
from test_workspace import document


class ApplyTests(TestCase):
    def setUp(self):
        self.settings = Settings(Path(self.enterContext(TemporaryDirectory())))
        self.c = self.enterContext(self.client())
        self.job = dict(url="https://example.org/job/1?token=private", title="Staff Engineer",
                        company="Example", req="R10", description="Required Python skills. Preferred cloud engineering.")
        self.c.post("/api/resumes/base", files={"file": ("test.docx", document())}).raise_for_status()
        self.key = self.c.post("/api/apply", json=self.job).json()["key"]
        self.path = "/api/apply/" + self.key
        self.record = self.c.post("/api/facts", json={"category":"skill", "text":"Python engineering"}).json()

    def client(self):
        return TestClient(create_app(self.settings), headers={"origin":"http://testserver"})

    def approve(self):
        self.c.post("/api/facts/"+self.record["record_id"]+"/review",
                    json={"expected_revision":1,"decision":"approved"}).raise_for_status()

    def preview(self):
        return self.c.post(self.path+"/preview", json={}).json()

    def test_export(self):
        self.assertEqual(self.preview()["draft"]["facts"], [])
        self.approve()
        data = self.preview()
        self.assertEqual(data["draft"]["chosen"], [0])
        self.assertNotIn("private", data["job"]["url"])
        args = dict(selection=data["selection"], highlights=[0], header=3, approved=True)
        for invalid in [dict(highlights=[-1]),dict(highlights=[1]),dict(approved=False)]:
            self.assertGreaterEqual(self.c.post(self.path+"/export", json=args|invalid).status_code,400)
        response = self.c.post(self.path+"/export", json=args)
        self.assertEqual(response.status_code,200,response.text)
        version = response.json()["id"]
        path = "/api/apply/files/"+version
        self.assertIn("Python engineering", PdfReader(BytesIO(self.c.get(path+".pdf").content)).pages[0].extract_text())
        word = self.c.get(path+".docx").content
        self.assertEqual(Document(BytesIO(word)).paragraphs[1].text, "Staff Engineer")
        pdf = PdfReader(BytesIO(self.c.get(path+".pdf").content))
        self.assertEqual(pdf.pages[0].extract_text().splitlines()[1].strip(), "Staff Engineer")
        self.c.post("/api/resumes/base", files={"file":("new.docx", document())}).raise_for_status()
        self.assertEqual(self.c.post(self.path+"/export",json=args).status_code,409)
        self.c.close()
        with self.client() as client:
            self.assertEqual(client.get(path+".docx").content,word)

    @patch("backend.apply.sources.listings")
    def test_links(self, listings):
        for url in ["http://localhost", "https://user@example.com", "https://127.0.0.1/"]:
            self.assertEqual(self.c.post("/api/apply",json={"url":url}).status_code,422)
        self.assertTrue(self.c.post("/api/apply",json={"url":self.job["url"]}).json()["manual"])
        listings.assert_not_called()
        url="https://jobs.lever.co/example/123"
        listings.return_value=([dict(self.job,url=url,id="123",board="lever:example",pay=None,location="US")],0)
        with patch("backend.apply.sources.verify",return_value=True):
            k=self.c.post("/api/apply",json={"url":url}).json()["key"]
            self.assertTrue(self.c.post("/api/apply/"+k+"/preview",json={}).json()["job"]["verified"])
            for link, expected in [(url+"/apply?utm_source=test", True), (url+"4", False),
                                   (url.replace("example", "different"), False)]:
                self.assertEqual(self.c.post("/api/apply/"+k+"/matches-link",
                                             json={"url":link}).json()["matches"], expected)
        with patch("backend.apply.sources.verify",return_value=False):
            self.assertTrue(self.c.post("/api/apply",json={"url":url}).json()["manual"])

    def test_history(self):
        with self.c.app.state.career.engine.begin() as conn:
            db.put(conn,db.receipts,"r",dict(company="example",ref="r10",status="rejected"))
        self.assertEqual(self.preview()["job"]["history"],"rejected")
        self.assertNotIn("draft",self.preview())
        other=self.c.post("/api/apply",json=dict(self.job,req="R11")).json()["key"]
        self.assertIn("draft",self.c.post("/api/apply/"+other+"/preview",json={}).json())

    def test_tracker_requisition(self):
        with self.c.app.state.career.engine.begin() as conn:
            db.put(conn, db.jobs, "another-link", {"requisition_id":"r10"}, employer_id=db.digest("example"))
            db.application(conn, "another-link", "APPLIED", {}, "synthetic")
        self.assertEqual(self.preview()["job"]["history"], "APPLIED")

    @patch("backend.tailoring.openai_responder")
    def test_model_selection(self, adapter):
        from dataclasses import replace
        self.approve()
        models = self.c.app.state.models
        models.workflow.settings = replace(self.settings,provider="openai",model="synthetic")
        with patch.object(models, "status", return_value={"connected":True}):
            self.preview()
            adapter.assert_not_called()
            for raw in ['[999]', '[true]', '["invented credential"]']:
                adapter.return_value.return_value=raw
                result=self.c.post(self.path+"/preview",json={"session":models.session})
                self.assertEqual(result.status_code,502)
            adapter.return_value.return_value="[0]"
            data=self.c.post(self.path+"/preview",json={"session":models.session}).json()
            self.assertEqual(data["draft"]["model"],"openai/synthetic")
            self.assertNotIn("test@example.invalid",adapter.return_value.call_args.args[0])

    def test_base_emphasis_without_approved_facts(self):
        doc=Document()
        doc.add_paragraph("Example Candidate")
        doc.add_paragraph("Built Python applications for engineering teams.")
        data=BytesIO()
        doc.save(data)
        self.c.post("/api/resumes/base",files={"file":("other.docx",data.getvalue())}).raise_for_status()
        draft=self.preview()
        self.assertEqual(draft["draft"]["emphasis"], [1])
        args=dict(header=1,highlights=[],approved=True,selection=draft["selection"],emphasis=[1])
        exported=self.c.post(self.path+"/export",json=args)
        self.assertEqual(exported.status_code,200,exported.text)
        word=self.c.get("/api/apply/files/"+exported.json()["id"]+".docx")
        self.assertTrue(Document(BytesIO(word.content)).paragraphs[-1].runs[0].bold)
        self.approve()
        self.assertEqual(self.c.post(self.path+"/export",json=args).status_code,409)

    def test_pdf_before_approval(self):
        from base64 import b64decode
        self.approve()
        data = self.preview()
        layout = dict(header=3, highlights=[0], selection=data["selection"])
        draft = self.c.post(self.path+"/pdf", json=layout).json()
        content = b64decode(draft["pdf"])
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertEqual(self.preview()["versions"], [])
        approved = dict(layout, approved=True, preview_hash=draft["checksum"])
        self.assertEqual(self.c.post(self.path+"/export",json=dict(approved, highlights=[])).status_code,409)
        version = self.c.post(self.path+"/export",json=approved).json()
        self.assertEqual(self.c.get("/api/apply/files/"+version["id"]+".pdf").content,content)

    def test_symbol_list_markers(self):
        from backend.resume_export import render, list_marker
        marker = "\uf0b7"
        self.assertEqual(list_marker("internal" + marker + " text"), "internal" + marker + " text")
        files, _ = render(["Example Candidate"], "Engineer",
                          [marker + " Built tools"], [marker + " Led testing"])
        pdf = PdfReader(BytesIO(files["pdf"])).pages[0].extract_text()
        word = "\n".join(p.text for p in Document(BytesIO(files["docx"])).paragraphs)
        for text in (pdf, word):
            self.assertEqual(text.count("•"), 2)
            self.assertIn("• Led testing", text)
            self.assertIn("• Built tools", text)
            self.assertNotIn(marker, text)

    def test_skip_preserves_original(self):
        from base64 import b64decode
        with patch("backend.apply.plan") as planner:
            original = self.c.post(self.path+"/preview", json={"skip":True}).json()["original"]
            planner.assert_not_called()
        content = b64decode(original["file"])
        self.assertEqual(content, self.c.app.state.resume_store.active_document().read_bytes())
        args = dict(base=original["base"], checksum=original["checksum"], approved=True)
        result = self.c.post(self.path+"/original",json=args)
        path = "/api/apply/files/"+result.json()["id"]
        self.assertEqual(self.c.get(path+".docx").content, content)
        self.assertEqual(self.c.get(path+".pdf").status_code,404)
        self.assertIn("draft",self.preview())
        self.c.post("/api/resumes/base", files={"file":("new.docx",document())}).raise_for_status()
        self.assertEqual(self.c.post(self.path+"/original",json=args).status_code,409)
        self.assertEqual(self.c.get(path+".docx").content,content)

    def test_shared_layout(self):
        from backend.resume_export import render, FAMILY
        files, _ = render(["Example"], "Engineer", [], ["Skills", "SQL", "- Built tools", "▪ Tested tools"], [3])
        doc = Document(BytesIO(files["docx"]))
        self.assertEqual({p.runs[0].font.name for p in doc.paragraphs}, {FAMILY})
        self.assertEqual([p.runs[0].font.size.pt for p in doc.paragraphs[-3:]], [9.5]*3)
        self.assertEqual([p.text[:2] for p in doc.paragraphs[-2:]], ["• ", "• "])

    def test_two_page_limit_and_reflow(self):
        from backend.resume_export import render, PageLimit
        from backend.tailoring import reflow
        first = "• Developed services " + "for distributed enterprise applications " * 2
        wrapped = [(first, "page 1"), ("across teams.", "page 1"), ("• New bullet", "page 1")]
        self.assertEqual(reflow(wrapped), [(first+" across teams.", "page 1"), wrapped[-1]])
        _, pages = render(["Example"], "Engineer", [], ["A short paragraph."]*79)
        self.assertEqual(pages, 2)
        with self.assertRaises(PageLimit):
            render(["Example"], "Engineer", [], ["A short paragraph."]*170)

    def test_carlito_section_rules_and_dates(self):
        from backend.resume_export import render
        body = ["Professional Summary", "Built systems.", "Professional Experience",
                "Example | 2021–Present", "Engineer", "• Maintained services."]
        files, count = render(["Candidate"], "Engineer", [], body, focused=True,
                              reconstructed=True, planned=True, expanded=True)
        self.assertEqual(count, 1)
        page = PdfReader(BytesIO(files["pdf"])).pages[0]
        fonts = [v.get_object()["/BaseFont"] for v in page["/Resources"]["/Font"].get_object().values()]
        self.assertTrue(any("Carlito-Bold" in f for f in fonts))
        self.assertEqual(sum(op == b"w" and args == [1.5] for args, op in page.get_contents().operations), 2)
        doc = Document(BytesIO(files["docx"]))
        self.assertEqual(doc.paragraphs[0].runs[0].font.name, "Carlito")
        self.assertIn('w:sz="12"', doc.paragraphs[2]._p.xml)
        self.assertIn("Example\t2021–Present", [p.text for p in doc.paragraphs])

    def test_targeting_keeps_roles_separate(self):
        from backend.resume_export import render
        body = ["Technical Skills", "Tools: SQL", "Platforms: Python", "Professional Experience",
                "Example A | 2021–Present", "• Built reports", "• Developed Python services",
                "Example B | 2017–2021", "• Maintained Python tools"]
        files, _ = render(["Example"], "Engineer", [], body, description="Python services")
        pdf = PdfReader(BytesIO(files["pdf"])).pages[0]
        text = pdf.extract_text()
        self.assertLess(text.index("Platforms:"), text.index("Tools:"))
        self.assertLess(text.index("Developed"), text.index("Built"))
        self.assertLess(text.index("Built"), text.index("Example B"))
        self.assertLess(text.index("Example B"), text.index("Maintained"))
        self.assertTrue(any("NotoSans" in font.get_object()["/BaseFont"]
                            for font in pdf["/Resources"]["/Font"].get_object().values()))

    def test_ready_and_history(self):
        def item(client):
            return client.get("/api/apply").json()[0]

        self.assertEqual(item(self.c)["status"], "Tailor resume")
        draft = self.preview()
        args = dict(selection=draft["selection"], highlights=[], header=2, approved=False)
        self.assertEqual(self.c.post(self.path+"/export", json=args).status_code, 409)
        self.assertEqual(item(self.c)["status"], "Tailor resume")
        version = self.c.post(self.path+"/export", json=dict(args, approved=True)).json()
        self.assertEqual(self.preview()["draft"]["saved_header"], 2)
        self.c.close()
        with self.client() as client:
            self.assertEqual(item(client)["status"], "Ready to apply")
            self.assertIsNone(item(client)["tracked"])
            self.assertNotIn("description", item(client))
            with client.app.state.career.engine.begin() as conn:
                db.put(conn, db.receipts, "tracked", dict(company="example",ref="r10",status="applied"))
            self.assertEqual(item(client)["status"], "applied")
            with patch("backend.apply.plan") as planner:
                history = client.get(self.path+"/history").json()
                planner.assert_not_called()
            self.assertEqual(history["job"]["description"], self.job["description"])
            self.assertEqual(history["versions"][0]["id"], version["id"])

    def test_original_ready(self):
        original = self.c.post(self.path+"/preview", json={"skip":True}).json()["original"]
        self.c.post(self.path+"/original",json=dict(base=original["base"],checksum=original["checksum"],
                                                   approved=True)).raise_for_status()
        row = self.c.get("/api/apply").json()[0]
        self.assertEqual(row["status"], "Ready to apply")
        self.assertTrue(row["original"])

    def rewrite_fixture(self):
        from dataclasses import replace
        doc=Document()
        for line in ["Example Candidate", "test@example.invalid", "Professional Summary",
                     "Built reliable Python tools for engineering teams.", "Experience",
                     "• Developed Python services for 12 teams."]:
            doc.add_paragraph(line)
        data=BytesIO()
        doc.save(data)
        self.c.post("/api/resumes/base",files={"file":("rewrite.docx",data.getvalue())}).raise_for_status()
        draft=self.preview()
        models=self.c.app.state.models
        models.workflow.settings=replace(self.settings,provider="openai",model="synthetic")
        self.enterContext(patch.object(models,"status",return_value={"connected":True}))
        layout=dict(selection=draft["selection"],header=2,highlights=[])
        pdf=self.c.post(self.path+"/pdf",json=layout).json()
        return dict(layout,preview_hash=pdf["checksum"],share=True,session=models.session,message="Shorten the summary")

    @patch("backend.rewriting.openai_responder")
    def test_rewrite_loop(self, adapter):
        import json
        args=self.rewrite_fixture()
        def respond(edits):
            adapter.return_value.return_value=json.dumps(dict(reply="Review this.",edits=edits))
            response=self.c.post(self.path+"/rewrite",json=args)
            self.assertEqual(response.status_code,200,response.text[:90])
            return response.json()
        self.assertEqual(respond([])["changes"],[])
        args["turns"]=[dict(message="Shorten the summary",reply="Which sentence?")]
        first=respond([dict(id="b3",text="Built reliable Python tools.")])
        args.update(selection=first["selection"],preview_hash=first["checksum"],message="Even shorter")
        second=respond([dict(id="b3",text="Built Python tools.")])
        sent=json.loads(adapter.return_value.call_args.args[0])
        self.assertEqual(sent["paragraphs"]["b3"]["current"],"Built reliable Python tools.")
        self.assertNotIn("test@example.invalid",str(sent))
        self.assertEqual(self.preview()["versions"],[])
        prior=self.c.post(self.path+"/pdf",json=dict(selection=first["selection"],header=2,highlights=[]))
        self.assertEqual(prior.json()["checksum"],first["checksum"])
        save=dict(header=2,highlights=[],selection=second["selection"],approved=True,preview_hash=second["checksum"])
        self.assertEqual(self.c.post(self.path+"/export",json=save).status_code,409)
        version=self.c.post(self.path+"/export",json=dict(save,reviewed_changes=True)).json()
        content=self.c.get("/api/apply/files/"+version["id"]+".docx").content
        self.assertIn("Built Python tools.",[p.text for p in Document(BytesIO(content)).paragraphs])
        self.assertEqual(self.preview()["selection"],second["selection"])
        self.assertEqual(version["checksums"]["pdf"],second["checksum"])

    @patch("backend.rewriting.openai_responder")
    def test_rewrite_rejections(self, adapter):
        import json
        args=self.rewrite_fixture()
        for change in (dict(share=False),dict(session="old"),dict(preview_hash="expired")):
            self.assertEqual(self.c.post(self.path+"/rewrite",json=args|change).status_code,409)
        adapter.assert_not_called()
        for key,text in [("b0","Another Name"),("b5","Developed Python services for 20 teams."),
                         ("b3","Built Kubernetes tools."),("b3","Led engineering teams.")]:
            adapter.return_value.return_value=json.dumps(dict(reply="Draft",edits=[dict(id=key,text=text)]))
            self.assertEqual(self.c.post(self.path+"/rewrite",json=args).status_code,422)
        adapter.return_value.return_value="not JSON"
        self.assertEqual(self.c.post(self.path+"/rewrite",json=args).status_code,502)
        self.approve()
        self.assertEqual(self.c.post(self.path+"/rewrite",json=args).status_code,409)

    @patch("backend.rewriting.session_responder")
    def test_rewrite_claude_highlight(self, adapter):
        from dataclasses import replace
        import json
        self.approve()
        args=self.rewrite_fixture()
        models=self.c.app.state.models
        models.workflow.settings=replace(self.settings,provider="anthropic",model="synthetic")
        layout=dict(selection=args["selection"],header=2,highlights=[0])
        pdf=self.c.post(self.path+"/pdf",json=layout).json()
        args.update(highlights=[0],preview_hash=pdf["checksum"])
        adapter.return_value.return_value=json.dumps(dict(reply="Updated.",edits=[
            dict(id="h0",text="Python"),dict(id="b5",text="Built Python services for 12 teams.")]))
        result=self.c.post(self.path+"/rewrite",json=args).json()
        self.assertEqual(len(result["changes"]),2)
        edited=self.c.post(self.path+"/pdf",json=dict(layout,selection=result["selection"])).json()
        self.assertEqual(edited["parent"],args["selection"])
        self.assertEqual(edited["checksum"],result["checksum"])
        other=self.c.post("/api/apply",json=dict(self.job,req="R12")).json()["key"]
        self.assertEqual(self.c.post("/api/apply/"+other+"/pdf",json=dict(layout,selection=result["selection"])).status_code,409)

    @patch("backend.rewriting.openai_responder")
    def test_rewrite_model_changes_during_turn(self, adapter):
        args=self.rewrite_fixture()
        def change(*_):
            self.c.app.state.models.session="changed"
            return '{"reply":"Updated","edits":[{"id":"b3","text":"Built Python tools."}]}'
        adapter.return_value.side_effect=change
        self.assertEqual(self.c.post(self.path+"/rewrite",json=args).status_code,409)
        self.assertEqual(self.preview()["versions"],[])

    @patch("backend.rewriting.session_responder")
    @patch("backend.rewriting.openai_responder")
    def test_title_reference_only(self, openai, session):
        job = dict(self.job, title="Staff Engineer II - R01571777", req="")
        key = self.c.post("/api/apply", json=job).json()["key"]
        path = "/api/apply/" + key
        draft = self.c.post(path+"/preview", json={}).json()
        layout = dict(selection=draft["selection"], header=3, highlights=[])
        original = self.c.post(path+"/pdf", json=layout).json()
        args = dict(layout, message="remove the R01571777 from title, it's a job reference number, no need to my resume",
                    session="offline", share=False, preview_hash=original["checksum"])
        updated = self.c.post(path+"/rewrite", json=args).json()
        self.assertEqual(updated["changes"], [dict(before=job["title"], after="Staff Engineer II")])
        openai.assert_not_called()
        session.assert_not_called()
        self.assertEqual(self.c.post(path+"/pdf",json=layout).json()["checksum"],original["checksum"])
        layout.update(selection=updated["selection"],approved=True,reviewed_changes=True,preview_hash=updated["checksum"])
        saved = self.c.post(path+"/export",json=layout).json()
        files = "/api/apply/files/"+saved["id"]
        doc = Document(BytesIO(self.c.get(files+".docx").content))
        self.assertEqual(doc.paragraphs[1].text,"Staff Engineer II")
        pdf = PdfReader(BytesIO(self.c.get(files+".pdf").content))
        self.assertEqual(pdf.pages[0].extract_text().splitlines()[1].strip(),"Staff Engineer II")
        self.assertEqual(self.c.get(path+"/history").json()["job"]["title"],job["title"])

    def test_reference_intent(self):
        from backend.rewriting import title_request
        job=dict(title="Engineer (JR12345)")
        for request in ["Remove the number", "Please drop the job reference", "delete the number from the header"]:
            self.assertEqual(title_request(request,job,{})[1]["title"],"Engineer")
        for request in ["Remove the phone number from the header", "Don't remove JR12345", "Remove a bullet"]:
            self.assertIsNone(title_request(request,job,{}))
        self.assertIsNone(title_request("Remove the number",dict(title="Engineer 2026"),{}))

    def test_simple_review(self):
        html = self.c.get("/").text
        self.assertIn("Use my own resume", html)
        for control in ("Modify resume", "Number of opening lines", "Emphasize relevant lines in place",
                        "Select up to six approved highlights", "Suggest highlights with connected model"):
            self.assertNotIn(control, html)
        self.approve()
        data = self.c.post(self.path+"/preview",json={"automatic": True}).json()
        self.assertEqual(data["layout"]["header"],3)
        self.assertEqual(data["layout"]["highlights"],[0])
        self.assertNotIn("draft",data)
        save = dict(data["layout"],approved=True,preview_hash=data["preview"]["checksum"])
        version = self.c.post(self.path+"/export",json=save).json()
        self.assertEqual(version["checksums"]["pdf"],data["preview"]["checksum"])
        with patch("backend.apply.plan") as planner:
            result = self.c.post(self.path+"/preview",json={"automatic":True,"skip":True}).json()
            self.assertIn("original",result)
            planner.assert_not_called()

    def test_automatic_overflow(self):
        from backend.resume_export import render, PageLimit
        self.approve()
        def limited(contact, title, highlights, body, *args, **kwargs):
            if highlights:
                raise PageLimit
            return render(contact,title,highlights,body,*args,**kwargs)
        with patch("backend.apply.render",side_effect=limited):
            data=self.c.post(self.path+"/preview",json={"automatic":True}).json()
            self.assertEqual(data["layout"]["highlights"],[])
            self.assertTrue(data["preview"]["pdf"])
        with patch("backend.apply.render",side_effect=PageLimit):
            data=self.c.post(self.path+"/preview",json={"automatic":True}).json()
            self.assertIn("two pages",data["error"])
            self.assertNotIn("preview",data)

    def test_header_excludes_metrics(self):
        from backend.tailoring import automatic_layout
        draft=dict(lines=[(t,"") for t in ["Example Person","Engineer | Architect",
                   "test@example.invalid","Built 300 systems in 2024"]],chosen=[],emphasis=[1,3])
        self.assertEqual(automatic_layout(draft),dict(header=3,emphasis=[3],highlights=[]))

    @patch("backend.resume_pipeline.openai_responder")
    def test_explicit_repair_is_bound_and_revalidated(self, adapter):
        import json
        session = self.rewrite_fixture()["session"]
        path = self.path + "/preview"
        payload = dict(automatic=True, tailor=True, session=session)
        criteria = [dict(quote=q, priority="required", match="DIRECT", sources=[k])
                    for q,k in [("Required Python", "b3"), ("cloud engineering", "b5")]]
        first = dict(id="b3", text="Built reliable Python tools.", sources=["b3"], criterion=0)
        second = dict(id="b5", text="Built Python services for 12 teams.", sources=["b5"], criterion=1)
        for wrong, change in [
            (dict(first, text="Built reliable Python tools for engineering teams."), dict(edits=[first])),
            (first, dict(edits=[], anchors=[["b3"],["b5"]])),
            (dict(first, criterion=1), dict(edits=[first,second], anchors=[["b3"],["b5"]])),
            (dict(first, text="Built reliable Python tools for engineering teams."),
             dict(edits=[dict(first,text="Built unsupported Kubernetes tools.")]))]:
            rows = [criteria[0],dict(criteria[1],sources=["b3"])] if wrong == first else criteria
            model = adapter.return_value
            model.reset_mock()
            other = second
            if wrong["criterion"] == 1:
                rows = [dict(criteria[0], sources=["b5"]), dict(criteria[1], sources=["b3"])]
                other = dict(second, criterion=0)
            model.side_effect = [json.dumps(dict(criteria=rows, edits=[wrong,other], gaps=[])),json.dumps(change)]
            failed = self.c.post(path,json=payload)
            self.assertEqual(failed.status_code,422)
            self.assertEqual(model.call_count,1)
            token = failed.headers["X-Draft-Repair"]
            self.assertEqual(self.c.post(path,json=dict(payload,repair="0"*32)).status_code,409)
            fixed = self.c.post(path,json=dict(payload,repair=token))
            self.assertEqual(model.call_count,2)
            if "Kubernetes" in str(change):
                self.assertEqual(fixed.status_code,422)
            else:
                self.assertEqual(fixed.status_code,200, fixed.text[:140])
                self.assertEqual(fixed.json()["audit"]["attempts"],2)
            self.assertEqual(self.c.post(path,json=dict(payload,repair=token)).status_code,409)
            self.assertEqual(model.call_count,2)

    @patch("backend.resume_pipeline.openai_responder")
    def test_first_draft_requires_job_specific_changes(self, adapter):
        import json
        args = self.rewrite_fixture()
        description = "Required Python tools. Own MCP gateways. Operate Kubernetes. " + "Other information. "*700 + "Python services for teams."
        key = self.c.post("/api/apply", json=dict(self.job, description=description)).json()["key"]
        path = "/api/apply/"+key
        payload = dict(automatic=True, tailor=True, session=args["session"])
        analysis = dict(gaps=[dict(quote="Own MCP gateways",sources=["b3"]),
                              dict(quote="Operate Kubernetes",sources=[])],criteria=[dict(quote="Required Python tools",priority="required",match="DIRECT",sources=["b3"]),
                                  dict(quote="Python services for teams",priority="responsibility",match="TRANSFERABLE",sources=["b5"])])
        edits = [dict(id="b3", text="Built reliable Python tools.",sources=["b3"],criterion=0),
                 dict(id="b5", text="Built Python services for 12 teams.",sources=["b5"],criterion=1)]
        good = dict(grounded=True,relevant=True,readable=True,issues=[],suggestions=[],gaps=[])
        advisory = dict(good, suggestions=["Consider shortening the opening."])
        bad = dict(advisory,grounded=False,issues=["Revise b3", ("Detailed review. "*15).strip()])
        mock=adapter.return_value
        for invalid in ([], edits[:1], [edits[0],dict(edits[1],criterion=3)],
                        [edits[0],dict(edits[1],text="Built services for 20 teams.")],
                        [edits[0],dict(edits[1],sources=["b3"])],
                        [dict(edits[0],text="Built Python tools with MCP gateways."),edits[1]]):
            mock.side_effect=iter([json.dumps(dict(analysis,edits=invalid))])
            self.assertEqual(self.c.post(path+"/preview",json=payload).status_code,422)
        mock.side_effect=iter([json.dumps(dict(gaps=[],criteria=[dict(c,quote="Invented qualification")
                                                        for c in analysis["criteria"]], edits=edits))])
        self.assertEqual(self.c.post(path+"/preview",json=payload).status_code,422)
        mock.reset_mock()
        mock.side_effect=iter([json.dumps(dict(analysis,edits=edits))])
        data=self.c.post(path+"/preview",json=payload).json()
        self.assertEqual(mock.call_count,1)
        sent=json.loads(mock.call_args.args[0])
        self.assertEqual(sent["description"],description)
        self.assertNotIn("test@example.invalid",str(sent))
        self.assertEqual(data["audit"]["reviews"],0)
        self.assertEqual(data["audit"]["gaps"],["Partial evidence · Own MCP gateways",
                                                "No evidence found · Operate Kubernetes"])
        self.assertEqual(data["audit"]["gap_sources"],[["b3"],[]])
        self.assertEqual([m["match"] for m in data["audit"]["matrix"]],
                         ["DIRECT", "TRANSFERABLE", "UNCONFIRMED", "GAP"])
        self.assertEqual(data["audit"]["plan"]["summary"], ["b3"])
        self.assertEqual(data["audit"]["matrix"][1]["targets"], ["b5"])
        self.assertTrue(data["preview"]["rewritten"])
        request=dict(data["layout"],session=args["session"],preview_hash=data["preview"]["checksum"])
        for invalid in (dict(request,preview_hash="old"),dict(request,session="old")):
            self.assertEqual(self.c.post(path+"/review",json=invalid).status_code,409)
        self.assertEqual(mock.call_count,1)
        mock.reset_mock()
        malformed = dict(good, gaps=["private example"]*6)
        mock.side_effect=map(json.dumps,[malformed,advisory])
        result=self.c.post(path+"/review",json=request)
        self.assertEqual(result.json(),advisory)
        self.assertEqual(mock.call_count,2)
        self.assertEqual(mock.call_args_list[0].args,mock.call_args_list[1].args)
        review=json.loads(mock.call_args.args[0])
        self.assertNotIn("previous",review)
        self.assertNotIn("feedback",review)
        self.assertNotIn("private example",str(adapter.call_args))
        self.assertEqual(review["replacements"][0]["sources"],["b3"])
        mock.reset_mock()
        mock.side_effect=iter([json.dumps(bad),"not json","not json",TimeoutError()])
        self.assertEqual(self.c.post(path+"/review",json=request).json(),bad)
        self.assertEqual(self.c.post(path+"/review",json=request).status_code,502)
        self.assertEqual(mock.call_count,3)
        self.assertEqual(self.c.post(path+"/review",json=request).status_code,502)
        self.assertEqual(mock.call_count,4)
        self.assertEqual(self.c.post(path+"/pdf",json=data["layout"]).json()["checksum"],request["preview_hash"])
        self.assertEqual(self.c.get(path+"/history").json()["versions"],[])

    def test_job_file_separate(self):
        doc=Document()
        doc.add_paragraph("One job only")
        output=BytesIO()
        doc.save(output)
        file={"file":("one.docx",output.getvalue())}
        base=self.c.app.state.resume_store.active()
        self.assertEqual(self.c.post(self.path+"/upload",files=file).status_code,409)
        result=self.c.post(self.path+"/upload",files=file,data={"approved":"true"}).json()
        self.assertEqual(self.c.app.state.resume_store.active(),base)
        self.assertEqual(self.c.get("/api/apply/files/"+result["id"]+".docx").content,output.getvalue())

    def test_multisource_summary_preserves_role_and_metrics(self):
        from backend.resume_pipeline import Writing, verify_edits
        evidence = {"b2":"Engineer focused on automation and monitoring.",
                    "b5":"• Built Python services for 12 teams.",
                    "b6":"• Delivered testing tools for 5 teams."}
        targets = {"b2":"summary","b5":"bullet","b6":"bullet"}
        criteria = [{"quote":"Python services"},{"quote":"testing tools"}]
        summary = dict(id="b2", text="Engineer building Python services and testing tools.",
                       sources=["b2","b5","b6"], criterion=0)
        bullet = dict(id="b6", text="Supported 5 teams with testing tools.", sources=["b6"], criterion=1)
        _, changes, issues = verify_edits(Writing(edits=[summary,bullet]), evidence, targets, criteria)
        self.assertFalse(issues)
        same = Writing(edits=[summary,dict(bullet,criterion=0)])
        self.assertIn("two distinct requirements",verify_edits(same,evidence,targets,criteria)[2][0])
        self.assertEqual(changes[0]["sources"],summary["sources"])
        for text, reason in [("Delivered testing tools for 5 teams.", "token similarity"),
                             ("Testing 5", "four words"), ("Delivered tools for 7 teams.", "numeric values")]:
            proposal = Writing(edits=[summary,dict(bullet,text=text)])
            errors = verify_edits(proposal, evidence, targets, criteria)[2]
            self.assertIn(reason,errors[0])
        for invalid in [dict(summary, sources=["b99"]),dict(summary,text="Engineer with 22 years of testing."),
                        dict(bullet, sources=["b5","b6"]), dict(bullet,text="Delivered tools for 7 teams.")]:
            self.assertTrue(verify_edits(Writing(edits=[invalid]), evidence, targets, criteria)[2])

    def test_reconstruction_requires_same_role_and_preserves_metrics(self):
        from backend.resume_pipeline import Writing, role_groups, verify_edits
        lines = ["Professional Experience", "Acme | 2021 to Present", "Engineer",
                 "• Built Python services for 12 teams.", "• Designed fault recovery and tested failover procedures.",
                 "Acme | 2019–2021", "Developer", "• Delivered tools for 4 teams.",
                 "• Improved test coverage.", "Education", "• Studied computing."]
        evidence = {f"b{i}": line for i, line in enumerate(lines)}
        targets = {k: "bullet" for k, line in evidence.items() if line.startswith("•")}
        self.assertEqual(role_groups(evidence, targets), [["b3","b4"],["b7","b8"]])
        self.assertEqual(role_groups(dict(evidence,b1="Acme",b5="Acme"), targets), [])
        criteria = [{"quote":"Python tools"},{"quote":"fault recovery"}]
        first = dict(id="b3", sources=["b3","b4"], criterion=0,
                     text="Built services in Python for 12 teams and designed fault recovery.")
        second = dict(id="b4", sources=["b4"], criterion=1,
                      text="Tested procedures for service failover.")
        def check(edit):
            return verify_edits(Writing(edits=[edit, second]), evidence, targets, criteria)
        _, changes, errors = check(first)
        self.assertFalse(errors)
        self.assertEqual(changes[0]["sources"],["b3","b4"])
        self.assertIn("Reconstruct", check(dict(first,sources=["b3"]))[2][0])
        for ids in (["b4"], ["b3","b8"], ["b3","b3"], ["b3","b2"], ["b3","b10"]):
            self.assertTrue(check(dict(first,sources=ids))[2])
        self.assertTrue(check(dict(first,text="Built Python services for 4 teams."))[2])

    @patch("backend.resume_pipeline.openai_responder")
    def test_distinct_job_focus_and_duplicate_retry(self, adapter):
        import base64
        import json
        session = self.rewrite_fixture()["session"]
        doc = Document()
        for line in ["Example Candidate", "General Engineer | Software", "test@example.invalid",
                     "Professional Summary", "Built Python tooling and tested cloud services.",
                     "Technical Skills", "Automation: Python tools", "Cloud: Azure services",
                     "Data: SQL", "Operations: Monitoring", "Testing: Regression tests",
                     "Delivery: Release pipelines", "Documentation: Technical writing",
                     "Experience", "• Built Python tools and tested cloud services for 12 teams."]:
            doc.add_paragraph(line)
        file = BytesIO()
        doc.save(file)
        self.c.post("/api/resumes/base",files={"file":("base.docx",file.getvalue())}).raise_for_status()
        good = dict(grounded=True,relevant=True,readable=True,issues=[],suggestions=[],gaps=[])
        def proposal(ids, intro, detail):
            themes = {"b6": "Automation: Tooling based on Python",
                      "b7": "Cloud: Services on Azure",
                      "b8": "Data: Working with SQL",
                      "b9": "Operations: Monitoring service operations",
                      "b10": "Testing: Regression test work",
                      "b11": "Delivery: Pipelines for releases",
                      "b12": "Documentation: Writing technical documentation"}
            return dict(skills=ids, edits=[
                *(dict(id=k,text=themes[k],sources=[k],criterion=0) for k in ids),
                dict(id="b4",text=intro,sources=["b4"],criterion=0),
                dict(id="b14",text=detail,sources=["b14"],criterion=1)])
        one = proposal(["b6","b8","b9","b11"],"Python tooling engineer who tested cloud services.",
                       "Built Python tools for 12 teams and tested cloud services.")
        two = proposal(["b10","b7","b9","b12"],"Cloud services tester with Python tooling experience.",
                       "Tested cloud services for 12 teams and built Python tools.")
        for idx, (title, quotes, replies) in enumerate([
                ("Automation Engineer", ["Python tools","building tooling"],[one]),
                ("Cloud Tester", ["Cloud testing","tested services"],[one,two])]):
            job = dict(self.job,url=f"https://example.org/jobs/{idx+20}",title=title,description=". ".join(quotes))
            key = self.c.post("/api/apply",json=job).json()["key"]
            criteria = [dict(quote=q,priority="required",match="DIRECT",sources=[k]) for q,k in zip(quotes,("b4","b14"))]
            adapter.return_value.side_effect=map(json.dumps,[dict(reply,gaps=[],criteria=criteria) for reply in replies])
            def generate():
                return self.c.post("/api/apply/"+key+"/preview",json=dict(automatic=True,tailor=True,session=session))
            if idx:
                duplicate=generate()
                self.assertEqual(duplicate.status_code,422)
                self.assertIn("duplicates",duplicate.json()["detail"])
            response=generate()
            self.assertEqual(response.status_code,200,response.text[:200])
            data = response.json()
            self.assertEqual(data["audit"]["attempts"],1)
            pdf = PdfReader(BytesIO(base64.b64decode(data["preview"]["pdf"])))
            text = " ".join(page.extract_text() for page in pdf.pages)
            self.assertIn(title,text)
            self.assertNotIn("General Engineer",text)
            self.assertIn("Testing:" if idx else "Automation:",text)
            self.assertNotIn("Automation:" if idx else "Testing:",text)
            self.assertIn("test@example.invalid",text)

    @patch("backend.job_sources.fetch")
    def test_temporal_careers_import(self, fetch):
        import json
        uid = "12345678-abcd-4000-b123-0123456789ab"
        link = "https://temporal.io/careers/" + uid
        apply_url = "https://jobs.ashbyhq.com/temporal/" + uid + "/application"
        item = dict(id=uid, title="Example Engineer", location="Remote", isListed=True,
                    descriptionPlain="Design and test distributed applications.", applyUrl=apply_url)
        board = {"jobs": [item]}
        fetch.side_effect = [board,json.dumps(item),board,json.dumps(item)]
        def submit(url):
            return self.c.post("/api/apply",json={"url":url}).json()
        key = submit(link + "/?utm_source=test")["key"]
        self.assertEqual(fetch.call_args_list[0].args[0],"https://api.ashbyhq.com/posting-api/job-board/temporal")
        self.assertEqual(fetch.call_args_list[1].args[0],apply_url)
        self.assertEqual(key,submit(apply_url)["key"])
        job = self.c.get("/api/apply/"+key+"/history").json()["job"]
        self.assertTrue(job["verified"])
        self.assertEqual(job["description"],item["descriptionPlain"])
        fetch.side_effect = [board,json.dumps(dict(item,isListed=False)),board]
        self.assertTrue(submit(link)["manual"])
        self.assertTrue(submit(link[:-1]+"0")["manual"])
        fetch.reset_mock()
        for url in [link.replace("temporal.io","temporal.io.example.org"),link+"/more",link[:-2]]:
            self.assertTrue(submit(url)["manual"])
        fetch.assert_not_called()

    def test_evidence_mapping_and_retention(self):
        from backend.resume_pipeline import Draft, check_mapping, check_retention, technology_sources
        from fastapi import HTTPException
        context = dict(description="Use Python and JavaScript to deliver reliable tools across the company.",
                       skill_candidates=["b1","b2","b3","b4","b5","b6","b7"],
                       evidence={"b1":"Leadership", "b2":"Testing","b3":"Security","b4":"Delivery",
                                 "b5":"Tools: Python and JavaScript","b6":"Planning","b7":"Monitoring"})
        context["required_technology"] = technology_sources(
            context["description"], context["skill_candidates"], context["evidence"])
        self.assertEqual(context["required_technology"], {"javascript": ["b5"], "python": ["b5"]})
        with self.assertRaises(HTTPException):
            check_retention(context, {"b1": "Python"})
        check_retention(context, {"b1": "Python", "b3": "JavaScript"})
        draft = Draft(criteria=[dict(quote=q,priority="required",match="DIRECT",sources=["b5"]) for q in ("Python","JavaScript")],
                      gaps=[],edits=[dict(id="b5",text=context["description"],sources=["b5"],criterion=0)])
        with self.assertRaises(HTTPException):
            check_mapping(draft,context)
        draft.edits[0].text="Built tools in JavaScript and Python."
        check_mapping(draft,context)
        for gap in [dict(quote="Invented requirement",sources=[]),dict(quote="Python",sources=["b99"])]:
            with self.assertRaises(HTTPException):
                check_mapping(Draft(**(draft.model_dump() | dict(gaps=[gap]))),context)

    @patch("backend.resume_pipeline.call")
    def test_reconstruction_and_verified_fact_provenance(self, call):
        from types import SimpleNamespace
        from fastapi import HTTPException
        from backend.resume_pipeline import Draft, tailor

        state = SimpleNamespace(models=SimpleNamespace(workflow=SimpleNamespace(
            settings=SimpleNamespace(provider="example", model="mock"))))
        def fact(status, text):
            return dict(status=status, record_id="example", revision=3,
                        payload=dict(category="skill", text=text))

        draft = dict(lines=[(t, None) for t in [
            "Name", "Professional Summary", "I write software for cloud platforms.",
            "Experience", "• Automated cloud service tests.", "• Maintained build pipelines."]],
            facts=[fact("rejected", "Rust"), fact("approved", "Python software development"),
                   fact("approved", "private@example.org"), fact("pending", "SQL")])
        layout = SimpleNamespace(header=1, highlights=[])
        job = dict(title="Developer", description="Python tools for service tests")
        response = Draft(criteria=[dict(quote=q, priority="required",match="DIRECT",sources=[k]) for q,k in (("Python","h1"),("service tests","b4"))],
                         gaps=[], edits=[
            dict(id="b2", text="I develop software with Python.", sources=["b2", "h1"], criterion=0),
            dict(id="b4", text="I automated tests for cloud services.", sources=["b4"], criterion=1),
            dict(id="b5", text="I maintained pipelines for builds.", sources=["b5"], criterion=1)])
        call.return_value = response
        result = tailor(state, "mock", job, draft, layout)
        self.assertEqual(result["fact_refs"], {"h1": ("example", 3)})
        self.assertEqual(result["prompt"], "tailor-v10.12")
        context = call.call_args.args[3]
        self.assertEqual(context["approved_categories"], {"h1": "skill"})
        self.assertEqual(set(k for k in context["evidence"] if k.startswith("h")), {"h1"})
        response.edits[-1].sources.append("h1")
        with self.assertRaises(HTTPException):
            tailor(state, "mock", job, draft, layout)
        response.edits.pop()
        with self.assertRaises(HTTPException):
            tailor(state, "mock", job, draft, layout)

    def test_reconstructed_role_pagination(self):
        from backend.resume_export import render
        body = ["Professional Experience", "Example A | 2021 to Present", "Engineer",
                *(["• Built services with automated validation."] * 19),
                "Example B | 2017 to 2021", "Developer", "• Maintained cloud services."]
        files, count = render(["Candidate"], "Engineer", [], body, reconstructed=True)
        self.assertEqual(count, 2)
        page = PdfReader(BytesIO(files["pdf"])).pages[1].extract_text()
        for part in ("Example B", "Developer", "Maintained cloud services"):
            self.assertIn(part, page)
        doc = Document(BytesIO(files["docx"]))
        self.assertTrue(doc.paragraphs[-2].paragraph_format.keep_with_next)
        self.assertEqual(doc.paragraphs[-1].runs[0].font.size.pt, 10.5)

    def test_writer_separates_current_and_former_roles(self):
        from types import SimpleNamespace
        from backend.resume_pipeline import draft_context
        lines = ["Candidate", "Experience", "First | 2020 to Present", "Engineer",
                 "• Build systems.", "• Test systems.", "Other | 2015 to 2020",
                 "Engineer", "• Built tooling.", "• Tested tooling."]
        context = draft_context(dict(title="Engineer", description="Systems"),
                                dict(lines=[(line, "") for line in lines], facts=[]),
                                SimpleNamespace(header=1, highlights=[]))
        self.assertEqual(context["past_role_bullets"], ["b8", "b9"])
        self.assertEqual(context["allowed_bullet_sources"]["b9"], ["b9", "b8"])
        self.assertEqual(context["allowed_bullet_sources"]["b4"], ["b4", "b5"])

    def test_reconstructed_credentials_reflow(self):
        from backend.resume_export import render
        files, _ = render(["Candidate"], "Engineer", [],
                          ["Certifications", "Credential A |", "Credential B"], reconstructed=True)
        doc = Document(BytesIO(files["docx"]))
        self.assertEqual(doc.paragraphs[-1].text, "Credential A | Credential B")

    def test_matrix_proof_and_planned_order(self):
        from backend.resume_pipeline import Draft, content_plan
        from backend.apply import render_draft, Layout
        from fastapi import HTTPException
        source = ["Candidate", "Experience", "Example | 2020 to Present", "Engineer",
                  "• Built search software.", "• Ran deployment reviews.",
                  "Other | 2015 to 2020", "Developer", "• Developed search.", "• Operated builds."]
        context = dict(evidence={f"b{i}": t for i,t in enumerate(source)},
                       targets={k:"bullet" for k in ("b4","b5","b8","b9")},
                       role_groups=[["b4","b5"],["b8","b9"]])
        draft = Draft(criteria=[
            dict(quote="Deployment reviews", match="DIRECT", sources=["b5"], priority="required"),
            dict(quote="Data discovery", match="TRANSFERABLE", sources=["b4"], priority="preferred")],
            gaps=[dict(quote="Own rollouts", sources=["b5"]), dict(quote="Kubernetes", sources=[])],
            edits=[dict(id=k, text=context["evidence"][k], sources=[k], criterion=i)
                   for k,i in zip(context["targets"], [1,0,1,0])])
        rows, plan = content_plan(draft,context)
        self.assertEqual([r["match"] for r in rows],["DIRECT","TRANSFERABLE","UNCONFIRMED","GAP"])
        self.assertEqual(rows[2]["targets"], [])
        self.assertEqual(plan["roles"], [["b5","b4"],["b9","b8"]])
        files,_ = render_draft(Layout(header=1,selection="mock",highlights=[]),
            dict(lines=[(t,"") for t in source],facts=[]),
            dict(focus=dict(candidates=[],selected=[],roles=plan["roles"])),
            dict(title="Search", description="Built search software"))
        for doc in [Document(BytesIO(files["docx"])).paragraphs, PdfReader(BytesIO(files["pdf"])).pages]:
            text = " ".join(p.text if hasattr(p,"text") else p.extract_text() for p in doc)
            self.assertLess(text.index("Ran deployment"), text.index("Built search"))
            self.assertLess(text.index("Built search"), text.index("Other |"))
            self.assertLess(text.index("Operated builds"), text.index("Developed search"))
        duplicate = draft.model_copy(deep=True)
        duplicate.gaps[0].quote = "DEPLOYMENT   REVIEWS"
        with self.assertRaises(HTTPException):
            content_plan(duplicate, context)
        with self.assertRaises(HTTPException):
            content_plan(draft, dict(context, targets=dict(context["targets"], b4="summary")))
        for invalid in (["b88"], ["b4"], ["b5", "b5"]):
            draft.criteria[0].sources = invalid
            with self.assertRaises(HTTPException):
                content_plan(draft, context)


class FastDraftTests(TestCase):
    def test_export_wording(self):
        from backend.resume_pipeline import EXPORT_WORDING, ACCOMPLISHMENTS
        self.assertIn("aggregate years", ACCOMPLISHMENTS)
        for text in ["Applying for Engineer", "12+ years of software engineering experience"]:
            self.assertTrue(EXPORT_WORDING.search(text))
        self.assertFalse(EXPORT_WORDING.search("Built platforms for 12 teams since 2022."))

    def test_compact_astra_draft(self):
        import json
        from threading import Lock
        from types import SimpleNamespace
        from backend.resume_pipeline import Draft, call, WRITER

        cfg = Settings(Path("."), provider="chatgpt", model="gpt-6.3-astra")
        models = SimpleNamespace(lock=Lock(), session="test", workflow=SimpleNamespace(settings=cfg),
                                 status=lambda: {"connected": True})
        data = dict(skill_candidates=["b2"], description="Python programming and debugging",
                    evidence={"b2": "Python"}, allowed_bullet_sources={"b3": ["b3"]})
        raw = dict(criteria=[["Python", "required", "DIRECT", "b2"],
                             ["debugging", "preferred", "TRANSFERABLE", "b3"]],
                   gaps=[], edits=[[0, "b2", "Languages: Python for programming"]])
        with patch("openai.OpenAI") as client:
            create = client.return_value.__enter__.return_value.responses.create
            event = SimpleNamespace(type="response.completed", response=SimpleNamespace(output_text=json.dumps(raw)))
            create.return_value.__enter__.return_value = [event]
            draft = call(models, "test", WRITER, data, Draft)
            create.assert_called_once()
            args = create.call_args.kwargs
            self.assertIn("verified result or operating scale", args["instructions"])
            self.assertIn("Never infer savings", args["instructions"])
            self.assertEqual(args["reasoning"], {"effort": "low"})
            sent = json.loads(args["input"][0]["content"])
            self.assertEqual(sent["description"], data["description"])
            self.assertEqual(sent["evidence"], data["evidence"])
            self.assertNotIn("allowed_bullet_sources", sent)
            self.assertEqual(draft.skills, ["b2"])
            self.assertEqual(draft.edits[0].sources, ["b2"])

    def test_astra_format_repair(self):
        import json
        from threading import Lock
        from types import SimpleNamespace
        from backend.resume_pipeline import Draft, call, WRITER, repair_draft, InvalidModelResponse

        cfg = Settings(Path("."), provider="chatgpt", model="gpt-6.3-astra")
        models = SimpleNamespace(lock=Lock(), session="test", workflow=SimpleNamespace(settings=cfg),
                                 status=lambda: {"connected": True})
        context = {"skill_candidates": []}
        compact = dict(criteria=[["Python", "required", "DIRECT", "b2"],
                                 ["debugging", "preferred", "TRANSFERABLE", "b3"]],
                       gaps=[], edits=[[0,"b2","I develop tools with Python."]])
        with patch("backend.resume_pipeline.session_responder") as provider:
            provider.return_value.side_effect = ["{unreadable example", json.dumps(compact)]
            with self.assertRaises(InvalidModelResponse) as err:
                call(models, "test", WRITER, context, Draft)
            self.assertNotIn("unreadable example", err.exception.detail)
            draft = repair_draft(models,"test",context,err.exception.failed_output,err.exception.reason)
            self.assertEqual(draft.edits[0].id, "b2")
            provider.return_value.side_effect = [draft.model_dump_json()]
            self.assertEqual(call(models, "test", WRITER, context, Draft), draft)

    def test_compact_invalid_priority_and_index(self):
        from backend.resume_pipeline import CompactDraft, InvalidModelResponse, parse_response
        with self.assertRaises(InvalidModelResponse):
            parse_response('{"criteria":[],"gaps":[],"edits":[[true,"b2","private"]]}', CompactDraft)
        with self.assertRaises(InvalidModelResponse) as error:
            CompactDraft(criteria=[("Python", "private", "DIRECT", "b2"),
                                   ("debugging", "preferred", "DIRECT", "b3")], gaps=[], edits=[]).expand([])
        self.assertNotIn("private", error.exception.detail)

    def test_expanded_accomplishments_stay_under_employer(self):
        from backend.resume_export import render
        first = "• Led a team building an internal platform for designers."
        second = "Built reporting tools for product engineers and design teams."
        body = ["Example | 2020 to 2024", "Engineer", first + " " + second,
                "Earlier | 2018 to 2020", "Developer", "• Delivered services for clients."]
        for expanded in (True, False):
            files, pages = render(["Candidate"], "Engineer", [], body, planned=True,
                                  reconstructed=True, expanded=expanded)
            self.assertLessEqual(pages, 2)
            doc = Document(BytesIO(files["docx"]))
            lines = [p.text for p in doc.paragraphs]
            expected = [first, "• " + second] if expanded else [body[2]]
            self.assertEqual(lines[lines.index("Engineer", 3)+1:lines.index(body[3])], expected)
            text = "".join(p.extract_text() for p in PdfReader(BytesIO(files["pdf"])).pages)
            self.assertEqual(text.count("•"), 3 if expanded else 2)

    def test_evidence_allocation_tracks_job_and_respects_employers(self):
        from backend.resume_pipeline import allocate_evidence
        evidence = dict(h1="Python orchestration", h2="Python orchestration",
                        h3="Audit logging", h4="Claims processing", h5="Python audit")
        roles = [dict(bullets=["b1"], projects=["h1", "h2", "h3"]),
                 dict(bullets=["b5"], projects=["h4"])]
        plan = allocate_evidence(dict(title="Python", description="orchestration audit"), evidence, roles)
        self.assertEqual(plan[0]["priority"], ["h1", "h3"])
        self.assertEqual(plan[1]["priority"], [])
        self.assertGreater(plan[0]["words"], plan[1]["words"])
        reverse = allocate_evidence(dict(title="Claims", description="processing"), evidence, roles)
        self.assertEqual(reverse[1]["priority"], ["h4"])
        self.assertGreater(reverse[1]["words"], reverse[0]["words"])
        self.assertGreaterEqual(reverse[0]["words"], 30)
        self.assertEqual(allocate_evidence(dict(title="", description=""), {}, []), [])

    def test_compact_citations_and_missing_target(self):
        from backend.resume_pipeline import CompactDraft, InvalidModelResponse
        rows = dict(criteria=[("Python services", "required", "DIRECT", "h1"),
                              ("cloud operations", "preferred", "TRANSFERABLE", "b3")],
                    gaps=[("service mesh", ""), ("platform design", "b3 h2")])
        draft = CompactDraft(**rows, edits=[(0, "b2 h1", "Built services using Python")]).expand([])
        self.assertEqual(draft.edits[0].id, "b2")
        self.assertEqual(draft.edits[0].sources, ["b2", "h1"])
        self.assertEqual([g.sources for g in draft.gaps], [[], ["b3", "h2"]])
        with self.assertRaises(InvalidModelResponse):
            CompactDraft(**rows, edits=[(0, " ", "No target")]).expand([])

    def test_focused_actions_preserve_metrics_and_dependent_sentences(self):
        from backend.resume_export import focused_rows
        first = "Designed a .NET platform for approximately 20 teams."
        second = "Introduced automated checks for failure modes in the shared platform."
        third = "Mentored engineers in three divisions through paired design reviews."
        rows = focused_rows("• " + " ".join([first, second, third]))
        self.assertEqual(rows, ["• " + t for t in (first, second, third)])
        for text in (first + " " + second, "• " + first + " This covered several divisions.",
                     "• " + first + " Built tools.", "• Maintained the U.S. Department of Energy portal."):
            self.assertEqual(focused_rows(text), [text])

    def test_role_targets_preserve_every_source_sentence(self):
        from backend.resume_pipeline import bullet_ranges
        from backend.resume_export import balanced_rows
        groups = [[f"b{i}" for i in group] for group in (range(5), range(5, 8), range(8, 10))]
        ranges = bullet_ranges(groups)
        self.assertEqual([(r["minimum"], r["maximum"]) for r in ranges], [(7, 8), (5, 6), (2, 3)])
        first = "Designed internal deployment tools to help product teams independently release their own services and monitor the health of each deployment."
        second = "Built automated checks to detect invalid configuration changes before deployment and alert service owners to errors in their release plans."
        edits = {k: "• " + first + " " + second for group in groups for k in group}
        rows = balanced_rows(edits, ranges)
        for group, expected in zip(groups, (8, 5, 3)):
            parts = [part for key in group for part in rows.get(key, [edits[key]])]
            self.assertEqual(len(parts), expected)
            self.assertEqual(" ".join(parts).replace("• ", ""), " ".join([first, second] * len(group)))
        self.assertFalse(balanced_rows({"b0": "• " + first}, bullet_ranges([["b0"]])))

    def test_positioning_changes_with_posting_and_keeps_scope(self):
        from backend.resume_pipeline import positioning, allocate_evidence
        evidence = {"h1": "Mentored engineers on adoption standards",
                    "h2": "Developed consulting roadmap for business stakeholders",
                    "h3": "Coding and testing software on Azure",
                    "h4": "Mentoring standards leadership and engineers"}
        roles = [dict(bullets=["b5"], projects=["h1", "h2", "h3"])]
        for description, top in [("Technical leadership and mentorship", "h1"),
                                 ("Customer journey and account plans", "h2"),
                                 ("Ship continuously with coding agents", "h3")]:
            job = dict(title="Engineer", description=description)
            focus = positioning(job, evidence, roles[0]["projects"])
            self.assertEqual(focus["sources"][0], top)
            self.assertNotIn("h4", focus["sources"])
        job = dict(title="Engineer", description="unrelated")
        self.assertFalse(positioning(job, evidence, evidence)["sources"])
        job["description"] = "software testing coding and adoption"
        plan = allocate_evidence(job, evidence, roles, ["h1"])
        self.assertEqual(plan[0]["priority"][0], "h1")

    def test_explicit_participation_terms(self):
        from backend.resume_pipeline import participation
        self.assertEqual(participation("Helped plan and collaborated on AI-assisted reviews."),
                         {"helped", "collaborated"})
        self.assertFalse(participation("Led AI-assisted reviews."))
