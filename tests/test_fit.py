"""JOB-009, JOB-011 and JOB-019. Synthetic owner preferences and career evidence."""
from unittest import TestCase

from backend.fit import Fit, Priorities, base_band
from backend.schemas import Profile


def job(**overrides):
    return dict(dict(title="Lead Software Engineer", location="Denver, US", arrangement=None,
                     description="Build workflows with LangGraph", company="Example", pay=None, posted=None),
                **overrides)


class FitTests(TestCase):
    def setUp(self):
        self.preferences = Priorities(technical=["LangGraph", "MCP", "AI platform"],
                                      leadership_titles=["Lead", "Architect"], industries=["Insurance"],
                                      remote_country="US", hybrid_city="Denver", base_floor=150000)
        self.fit = Fit(Profile(target_roles=["Data Architect"]), self.preferences, [
            dict(status="approved", payload=dict(category="experience",text="Built LangGraph workflows")),
            dict(status="pending", payload=dict(category="skill",text="MCP"))], "Managed an AI platform")

    def compare(self, preferred, alternate):
        for row in [preferred, alternate]:
            self.assertTrue(self.fit.evaluate(row))
        self.assertGreater(self.fit.order(preferred), self.fit.order(alternate))

    def test_experience_over_new_high_pay_and_title(self):
        strong = job(title="Software Engineer", posted="2020-01-01")
        weak = job(title="Data Architect", description="Hands-on leadership and MCP",
                   pay="Base salary USD 300,000", location="Remote US", posted="2025-01-01")
        self.compare(strong, weak)
        self.assertIn("Approved experience", strong["why"])
        self.assertIn("experience unconfirmed", weak["why"])
        self.assertNotIn("score", strong)

    def test_role_then_domain_then_base(self):
        self.compare(job(), job(title="Software Engineer", company="Example Insurance"))
        self.compare(job(company="Example Insurance"), job(pay="Base salary $300K"))
        self.compare(job(pay="Base salary USD 160,000"), job(location="United States remote"))
        self.compare(job(pay="Base salary $120–200K"), job(pay="$250K total compensation"))
        self.assertEqual(base_band(job(pay="OTE $250K"), 150000), "unknown")
        self.assertEqual(base_band(job(pay="Base pay CAD $250K"), 150000), "unknown")

    def test_location_then_date(self):
        self.compare(job(location="Remote US"), job(arrangement="hybrid", posted="2025-01-01"))
        self.compare(job(arrangement="hybrid"), job(location="Remote Canada"))
        self.compare(job(posted="2025-01-01"), job(posted="2020-01-01"))

    def test_provisional_is_not_an_approved_fact(self):
        role = job(description="AI platform engineering")
        self.assertTrue(self.fit.evaluate(role))
        self.fit.order(role)
        self.assertIn("unreviewed", role["why"])
        self.assertNotIn("Approved", role["why"])
        self.assertFalse(self.fit.evaluate(job(title="Accountant",description="Accounting")))
