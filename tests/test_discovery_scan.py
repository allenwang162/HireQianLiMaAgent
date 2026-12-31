"""JOB-001–011, JOB-014–018. No network, credentials or private data."""
import json
from datetime import datetime, timedelta, timezone
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import job_sources as adapters
from backend.config import Settings
from backend.main import create_app
from backend.queue_scan import Options


RECENT = (datetime.now(timezone.utc)-timedelta(days=1)).isoformat()


def fixture(url, **kwargs):
    if "boards-api.greenhouse.io" in url:
        return {"jobs": [dict(id=i, company_name="Example", title=title, content="Develop and lead insurance systems with LangGraph", requisition_id="R"+str(i),
                              location={"name": "US remote"}, first_published=RECENT,
                              absolute_url="https://job-boards.greenhouse.io/example/jobs/"+str(i))
                         for i, title in [(1, "Software Engineer"), (2, "Software Engineer"), (3, "Sales")]]}
    if "jobs/1" in url:
        return '<h1>Software Engineer</h1>Base salary $100,000 – $120,000<form id="application-form">'
    if "jobs/2" in url or "jobs/3" in url:
        return "Job is no longer available"
    if "api.lever.co" in url:
        raise ValueError
    raise AssertionError(url)


class ScanTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.settings = Settings(Path(tmp.name))
        self.options = {"market":False, "boards": ["greenhouse:example", "lever:other"]}
        self.origin = {"Origin":"http://testserver"}

    def approve(self, c):
        record = c.post("/api/facts",json={"category":"skill","text":"LangGraph"}).json()
        c.post("/api/facts/"+record["record_id"]+"/review",json={"expected_revision":1,"decision":"approved"}).raise_for_status()
        c.app.state.career.save_setting("ranking_preferences",dict(technical=["LangGraph"],industries=["Insurance"],remote_country="US"))

    def client(self):
        return TestClient(create_app(self.settings), headers=self.origin)

    @patch("backend.job_sources.fetch", side_effect=fixture)
    def test_scan_restart_history_and_partial(self, fetch):
        with self.client() as c:
            self.approve(c)
            c.put("/api/profile", json={"target_roles":["Software Engineer"]}).raise_for_status()
            result = c.post("/api/discovery/scan", json=self.options).json()
            self.assertEqual(result["attempted"], 2)
            self.assertIn("unavailable", result["coverage"]["lever:other"])
            self.assertEqual(len(result["jobs"]), 1)
            item = result["jobs"][0]
            self.assertTrue(item["new"])
            self.assertEqual(item["pay"], "$100,000 – $120,000")
            self.assertEqual(item["posted"], RECENT)
            self.assertEqual(item["req"], "R1")
            decision = {"key":item["key"], "status":"Applied"}
            self.assertFalse(c.put("/api/discovery/decision", json=decision).json()["jobs"])
        with self.client() as c:
            self.assertFalse(c.post("/api/discovery/scan", json=self.options).json()["jobs"])
            decision["status"] = "Restore"
            self.assertEqual(c.put("/api/discovery/decision",json=decision).status_code,409)
            self.assertFalse(c.get("/api/discovery/queue").json()["jobs"])
            for line in ["gmail | Example | R1 | confirmed", "gmail | Example | R1 | rejected", "linkedin | example | Software Engineer | applied"]:
                result = c.post("/api/discovery/scan", json=dict(self.options,history=line)).json()
                self.assertFalse(result["jobs"])
                self.assertFalse(result["prior"])
            fetch.side_effect = ValueError
            self.assertFalse(c.post("/api/discovery/scan", json=self.options).json()["jobs"])

    @patch("backend.queue_scan.time.sleep")
    @patch("backend.job_sources.search")
    @patch("backend.job_sources.fetch", side_effect=fixture)
    def test_search_lead_never_becomes_evidence(self, fetch, search, pause):
        search.return_value = [{"title":"Example: Software Engineer", "url":"https://job-boards.greenhouse.io/example/jobs/1"}]
        with self.client() as c, patch("backend.queue_scan.os.getenv", return_value="mock"):
            self.approve(c)
            c.put("/api/profile", json={"target_roles":["Software Engineer"]})
            result = c.post("/api/discovery/scan", json={"market":False,"query":"Software Engineer","boards":[]}).json()
            self.assertEqual(search.call_count, 5)
            self.assertEqual(result["jobs"][0]["sources"][1:], list(adapters.SITES))
            fetch.side_effect = ValueError
            self.assertFalse(c.post("/api/discovery/scan", json={"market":False,"query":"Engineer","boards":[]}).json()["jobs"])

    @patch("backend.job_sources.verify", return_value=True)
    @patch("backend.job_sources.listings")
    def test_technical_evidence_controls_verification_and_final_order(self, listings, verify):
        rows = [adapters.normalize("greenhouse:example", dict(
            id=n, title="Software Engineer", company_name="Example", location={"name":"US"},
            absolute_url=f"https://job-boards.greenhouse.io/example/jobs/{n}",
            first_published=RECENT,
            content="Built LangGraph workflows" if n == 7 else "Base salary USD 300,000"))
            for n in range(1, 8)]
        listings.return_value = rows, 0
        with self.client() as c:
            store = c.app.state.career
            store.save_setting("ranking_preferences", {"technical":["LangGraph"], "base_floor":150000})
            with patch("backend.queue_scan.resume_text", return_value="Implemented LangGraph"):
                result = c.post("/api/discovery/scan", json={"market":False,"boards":["greenhouse:example"]}).json()
            self.assertEqual(verify.call_count, 7)
            self.assertFalse(result["jobs"])
            entry = next(j for j in result["review"] if j["id"]=="7")
            self.assertIn("unreviewed", entry["why"])
            self.assertIn("score", entry)

    def test_reject_unsafe_sources(self):
        for link in ("http://127.0.0.1", "https://jobs.dayforcehcm.com.evil.com/a/b/jobs/1",
                     "https://localhost@jobs.dayforcehcm.com/a/b/jobs/1"):
            with self.assertRaises(ValueError):
                Options(boards=[],links=[link])
        with self.assertRaises(ValueError):
            Options(boards=["greenhouse:../etc"])
        with self.assertRaises(ValueError):
            Options(boards=[],history="malformed history")

    def test_ashby_lever_identity_and_pay(self):
        j = dict(id="abc",title="Engineer",location="Remote",applyUrl="https://jobs.ashbyhq.com/example/abc/application",
                 compensation={"compensationTierSummary":"USD 10–20"})
        row = adapters.normalize("ashby:example", j)
        self.assertEqual(row["pay"], "USD 10–20")
        with patch.object(adapters,"fetch") as fetch:
            fetch.return_value = '{"id":"abc","title":"Engineer","isListed":true}'
            self.assertTrue(adapters.verify(row))
            fetch.return_value = '{"id":"abc","title":"Engineer","isListed":false}'
            self.assertFalse(adapters.verify(row))
        j.update(text="Engineer", applyUrl="https://jobs.lever.co/example/abc/apply",
                 salaryRange={"currency":"USD","min":10,"max":20,"interval":"year"})
        self.assertEqual(adapters.normalize("lever:example", j)["pay"], "USD 10–20 year")
        j["applyUrl"] = "https://example.invalid/apply"
        self.assertIsNone(adapters.normalize("lever:example", j))

    @patch("backend.job_sources.fetch")
    def test_direct_application_evidence(self, fetch):
        url = "https://example.wd5.myworkdayjobs.com/en-US/ext/job/Remote/Engineer_R1"
        job = {"@type":"JobPosting","title":"Engineer","identifier":{"value":"R1"},
               "hiringOrganization":{"name":"Example"},"jobLocation":{"address":{"addressLocality":"City"}}}
        fetch.return_value = '<script type="application/ld+json">'+json.dumps(job)+'</script>'
        row = adapters.employer_listing(url)
        self.assertFalse(adapters.verify(row))
        fetch.return_value += url + "/apply"
        self.assertTrue(adapters.verify(row))
        fetch.return_value = json.dumps(dict(jobPostingId=1,jobTitle="Engineer",jobReqId="R1",isInternal=False,
                                            postingStatus=1,jobApplicationTemplateId=5,
                                            postingLocations=[{"formattedAddress":"City"}]), separators=(",",":"))
        row = adapters.employer_listing("https://jobs.dayforcehcm.com/example/site/jobs/1")
        self.assertFalse(adapters.verify(row))
        fetch.return_value += '<button>Apply now</button>'
        self.assertTrue(adapters.verify(row))

    @patch("backend.job_sources.verify")
    @patch("backend.job_sources.listings")
    @patch("backend.market.discover")
    def test_initial_window_top_20_then_reverified_carryovers(self, discover, listings, verify):
        from backend.queue_scan import LEGACY_STARTERS
        discover.return_value = (["greenhouse:outside"], "2026-01-01T00:00:00Z", 40, 0)
        start = datetime.now(timezone.utc) - timedelta(hours=2)
        def listing(n, days):
            date = (start-timedelta(days=days)).isoformat() if days is not None else None
            return adapters.normalize("greenhouse:outside", dict(
                id=n, requisition_id=f"R{n}", title="Software Engineer", company_name="Outside", location={"name":"Remote US"},
                content="Develop and lead insurance systems with LangGraph",
                absolute_url=f"https://job-boards.greenhouse.io/outside/jobs/{n}", first_published=date))

        def rows(board):
            return [listing(i, 1) for i in range(1, 38)] + [
                listing(38, 8), listing(39, None), listing(40, -2),
                listing(41, 7), listing(42, -0.02)], 0
        listings.side_effect = rows
        verify.side_effect = lambda row: row["id"] != "1"
        with self.client() as c, patch("backend.discovery_graph.now",return_value=start.isoformat()):
            self.approve(c)
            c.app.state.career.save_setting("scan_options",{"boards":LEGACY_STARTERS})
            self.assertEqual(c.get("/api/discovery/queue").json()["options"]["boards"], [])
            result = c.post("/api/discovery/scan",json={}).json()
            self.assertTrue(result["initial"])
            self.assertEqual(result["candidates"], 38)
            self.assertEqual(result["undated"], 1)
            self.assertEqual(len(result["jobs"]),20)
            self.assertEqual(result["attempted"],38)
            self.assertFalse({"1","38","39","40","42"} & {j["id"] for j in result["jobs"]})
        verify.reset_mock()
        with self.client() as c:
            result = c.post("/api/discovery/scan",json={}).json()
            self.assertEqual([r["id"] for r in result["jobs"] if r["new"]],["42"])
            self.assertEqual(result["jobs"][0]["id"],"42")
            self.assertEqual(len(result["jobs"]),20)
            self.assertEqual(verify.call_count,22)
            self.assertFalse(any(r["new"] for r in c.post("/api/discovery/scan",json={}).json()["jobs"]))
            self.assertEqual(verify.call_count,43)

    @patch("backend.market.discover", side_effect=ValueError)
    def test_index_outage_does_not_consume_initial_window(self, discover):
        with self.client() as c:
            result = c.post("/api/discovery/scan",json={}).json()
            self.assertFalse(result["window"])
            self.assertIn("unavailable",result["coverage"]["Public index"])

    @patch("backend.job_sources.fetch")
    def test_changed_index_only_and_safe_chunk_paths(self, fetch):
        import gzip
        from backend.market import discover, chunk
        from backend.fit import Fit, Priorities
        from backend.schemas import Profile
        fit = Fit(Profile(),Priorities(),[],"")
        version = "2026-01-01T00:00:00Z"
        data = {"last_updated":version, "chunks":["jobs_chunk_1.json.gz"]}
        lead = {"ats":"Ashby", "first_seen":version,"title":"Developer","url":"https://jobs.ashbyhq.com/other/abc"}
        fetch.side_effect=[data,gzip.compress(json.dumps([lead]).encode()),data]
        self.assertEqual(discover(fit,0,None)[0],["ashby:other"])
        self.assertFalse(discover(fit,0,version)[0])
        with self.assertRaises(ValueError):
            chunk("../private")
        self.assertEqual(fetch.call_count,3)
