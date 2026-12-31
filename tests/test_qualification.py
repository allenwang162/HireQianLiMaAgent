"""JOB-022–027. Isolated synthetic job, credential-free provider and clock."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

import httpx
from sqlalchemy import select, func

from backend import qualification as q, opportunities as db, job_sources as ats
from backend.config import Settings
from backend.daily import Morning
from backend.database import CareerStore, now
from backend.fit import Fit, Priorities
from backend.queue_scan import Scanner, Options, Decision
from backend.schemas import Profile, ReviewInput


def listing(req, posting="1", **fields):
    item = dict(id=posting,title="Principal Engineer",location={"name":"US Remote"},company_name="Example",
                content="Hands-on technical leadership. Build insurance platforms with LangGraph and MCP.",
                requisition_id=req, first_published=now(),absolute_url=f"https://job-boards.greenhouse.io/sample/jobs/{posting}?ref=ignored")
    item.update(fields)
    return ats.normalize("greenhouse:sample",item)


class DiscoveryTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = CareerStore(Path(root.name))
        self.store.initialize()
        self.addCleanup(self.store.close)
        self.prefs = Priorities(technical=["LangGraph","MCP"],leadership_titles=["Principal"],industries=["Insurance"],
                                home_state="OH",remote_country="US",base_floor=150000)
        self.store.save_setting("ranking_preferences",self.prefs.model_dump())
        record = self.store.add_record("fact",dict(category="experience",text="Developed LangGraph and MCP"),{})
        self.store.review("fact",record["record_id"],ReviewInput(expected_revision=1,decision="approved"))
        self.opts = Options(market=False,boards=["greenhouse:sample"])
        self.scanner = Scanner(self.store)
        self.fit = Fit(Profile(),self.prefs,self.store.records("fact"),"")
        self.items = [listing("R1"),listing("R2","2")]
        self.fetch = self.enterContext(patch("backend.job_sources.listings",side_effect=lambda b:([dict(x) for x in self.items],0)))
        self.page = self.enterContext(patch("backend.job_sources.fetch",return_value='<h1>Principal Engineer</h1><form id="application-form">'))

    def test_exact_history_and_aliases(self):
        self.items.append(listing("R1","3"))
        result = self.scanner.scan(self.opts)
        self.assertEqual(len(result["jobs"]),2)
        first = next(j for j in result["jobs"] if j["req"]=="R1")
        self.scanner.decide(Decision(key=first["key"],status="Rejected"))
        self.items = [listing("R1","4"),listing("R2","2")]
        second = Scanner(self.store).scan(self.opts)
        self.assertEqual([j["req"] for j in second["jobs"]],["R2"])
        with self.store.engine.connect() as conn:
            self.assertEqual(conn.scalar(select(func.count()).select_from(db.jobs)),2)
            self.assertEqual(conn.scalar(select(func.count()).select_from(db.aliases)),3)
            self.assertEqual(conn.scalar(select(db.jobs.c.availability).where(db.jobs.c.id==first["key"])),"VERIFIED_OPEN")

    def test_generic_receipt_and_state_restriction(self):
        self.items[0]["description"] += " Remote US excluding Ohio."
        result = self.scanner.scan(self.opts.model_copy(update={"history":"gmail | Example | | confirmed"}))
        self.assertEqual(result["ambiguous"],1)
        self.assertEqual([r["req"] for r in result["jobs"]],["R2"])
        self.assertEqual(self.page.call_count,1)
        with self.store.engine.connect() as conn:
            self.assertIsNone(conn.scalar(select(db.applications.c.status)))

    def test_unavailable_is_not_closed(self):
        self.page.side_effect = [httpx.ReadTimeout("timeout"), "Job is no longer available"]
        result = self.scanner.scan(self.opts)
        self.assertFalse(result["jobs"])
        with self.store.engine.connect() as conn:
            self.assertEqual(set(conn.scalars(select(db.jobs.c.availability))),{"CLOSED","UNVERIFIED"})
        self.page.side_effect = None
        self.page.return_value = "<h1>All positions</h1>"
        self.assertFalse(ats.verify(self.items[0]))

    def test_explicit_score(self):
        row = self.items[0]
        self.fit.evaluate(row)
        row.update(availability="VERIFIED_OPEN")
        for _ in range(2):
            q.score(row,self.fit,q.Rubric(),row["posted"])
            self.assertEqual(row["breakdown"]["compensation"],7.5)
            self.assertEqual(row["score"],93)
            self.assertIsNone(row["pay"])
        with self.assertRaises(ValueError):
            q.Rubric(role=35)

    def test_resume_after_failure(self):
        with patch.object(self.scanner,"persist",side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                self.scanner.scan(self.opts)
        pending = self.store.setting("scan_pending")
        result = Scanner(self.store).scan(self.opts)
        self.assertEqual(result["run"],pending["run"])
        self.assertEqual(self.fetch.call_count,1)
        self.assertEqual(self.page.call_count,2)
        self.assertEqual(len(result["jobs"]),2)

    def test_morning(self):
        self.store.save_setting("scan_options",dict(market=False,boards=self.opts.boards,morning=True,hour=8))
        timer = Morning(self.scanner)
        day = datetime(2026,1,1,7,tzinfo=timezone.utc)
        for hours in [0,1,2,25]:
            timer.tick(day+timedelta(hours=hours))
        self.assertEqual(self.fetch.call_count,2)

    def test_structured_model_evidence(self):
        response = dict(required=["LangGraph"],preferred=[],matches=[dict(skill="LangGraph",fact=1,quote="LangGraph")],
                        gaps=[],transferable=[],seniority="Principal",responsibilities=["Build"],
                        location_evidence=None,compensation_evidence=None,explanation="LangGraph match",
                        confidence="medium",technical=3,role=3,industry=2)
        cfg=Settings(self.store.private_dir,provider="openai")
        with patch("backend.qualification.openai_responder") as adapter:
            adapter.return_value.return_value=json.dumps(response)
            self.assertEqual(q.assess(cfg,self.items[0],{1:"Used LangGraph"},Profile())["technical"],3)
            with self.assertRaises(ValueError):
                q.assess(cfg,self.items[0],{1:"Unrelated"},Profile())

    def test_upgrade_preserves_prior_when_latest_scan_was_empty(self):
        existing = self.scanner.scan(self.opts)
        self.store.save_setting("latest_scan", dict(ranking="experience-first",jobs=[],
                                                   prior=existing["jobs"],window=existing["window"]))
        view = self.scanner.view()
        self.assertFalse(view["jobs"])
        self.assertEqual(len(view["prior"]),2)
        self.assertTrue(view["window"]["through"])
        checked = self.scanner.scan(self.opts)
        self.assertEqual(len(checked["jobs"]),2)
        self.assertTrue(all(not j["new"] for j in checked["jobs"]))
