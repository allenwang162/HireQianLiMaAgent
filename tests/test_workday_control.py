from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.job_browser import Stop
from backend.workday_control import Draft, save_pdf


class BrowserControlTests(TestCase):
    def test_bound_draft(self):
        origin = "https://sample.wd1.myworkdayjobs.com"
        page = SimpleNamespace(url=origin+"/Careers/job/City/Engineer_R123/apply", main_frame=object())
        gate = Draft(page, "t")
        url = origin+"/wday/cxs/sample/Careers/jobApplication/" + "a"*32 + "/contactInformation"
        req = SimpleNamespace(url=url, frame=page.main_frame, redirected_from=None,
                              resource_type="fetch", method="PUT", post_data_json={"city":"Example"},
                              headers={"content-type":"application/json"})
        self.assertTrue(gate.permits(page, req))
        for req.url in [url.replace("contactInformation","submit"),url+"?action=submit",
                        url.replace("a"*32,"b"*32),url.replace("sample.","other.")]:
            self.assertFalse(gate.permits(page, req))
        req.url = url
        req.post_data_json = {"payload":[{"submitApplication":True}]}
        self.assertFalse(gate.permits(page, req))
        req.post_data_json = {"city":"Example"}
        page.url += "/other"
        self.assertFalse(gate.permits(page, req))

    def test_recovery_scope_before_manual_handoff(self):
        origin = "https://sample.wd1.myworkdayjobs.com"
        posting = origin + "/Careers/job/City/Engineer_R123"
        page = SimpleNamespace(url=posting, main_frame=object())
        gate = Draft(page, "t", recovery=True)
        req = SimpleNamespace(url=origin+"/wday/cxs/sample/Careers/jobApplication/"+"a"*32+"/resume",
                              frame=page.main_frame, redirected_from=None, resource_type="xhr",
                              method="POST", post_data_json={"file":"sample"},
                              headers={"content-type":"application/json"})
        self.assertFalse(gate.permits(page, req))
        page.url = posting.replace("R123", "R124") + "/apply"
        self.assertFalse(gate.permits(page, req))
        page.url = posting + "/apply/applyManually"
        self.assertTrue(gate.permits(page, req))
        req.url = req.url.replace("/resume", "/submit")
        self.assertFalse(gate.permits(page, req))

    def test_localized_candidate_home_recovery(self):
        origin = "https://huntington.wd12.myworkdayjobs.com"
        page = SimpleNamespace(url=origin+"/HNBcareers/job/City-OH/Engineer_R123", main_frame=object())
        gate = Draft(page, "t", recovery=True)
        req = SimpleNamespace(url=origin+"/wday/calypso/cxs/jobApplication/huntington/"+"a"*32+"/resume",
                              frame=page.main_frame, redirected_from=None, resource_type="xhr",
                              method="POST", post_data_json={"file":"sample"},
                              headers={"content-type":"application/json"})
        localized = origin+"/en-US/HNBcareers/job/City%2C-OH/Engineer_R123/apply"
        page.url = localized
        self.assertTrue(gate.permits(page, req))
        for old, new in [("R123","R124"),("City","Other"),("HNBcareers","Other"),
                         ("Engineer","Architect"),("%2C","%2F"),("huntington","other")]:
            page.url = localized.replace(old,new)
            self.assertFalse(gate.permits(page, req))

    def test_private_pdf(self):
        f = dict(posting=dict(company="../Sample", title="Engineer / Platform"),
                 requisition="R123", version="test")
        with TemporaryDirectory() as root:
            path = save_pdf(Path(root), f, b"sample")
            self.assertTrue(path.is_relative_to(Path(root)/"Applications"))
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(save_pdf(Path(root), f, b"sample"), path)
            with self.assertRaises(Stop):
                save_pdf(Path(root), f, b"different")

    def test_resume_save_across_step_change(self):
        origin = "https://huntington.wd12.myworkdayjobs.com"
        page = SimpleNamespace(url=origin+"/HNBcareers/job/City/Engineer_R123/apply/autofillWithResume",main_frame=object())
        gate = Draft(page, "t")
        page.url = page.url.removesuffix("/autofillWithResume")
        url = origin+"/wday/calypso/cxs/jobApplication/huntington/"+"a"*32+"/resume"
        req = SimpleNamespace(url=url, frame=page.main_frame, redirected_from=None,
                              resource_type="xhr", method="POST", post_data_json={"file":"sample"},
                              headers={"content-type":"application/json;charset=UTF-8"})
        self.assertTrue(gate.permits(page,req))
        for suffix in ["submit", "resume?submit=true", "finalize", "resume/submit"]:
            req.url = url.removesuffix("resume")+suffix
            self.assertFalse(gate.permits(page,req))
        req.url = url
        for data in [{"intent":"submitApplication"},{"nested":{"finalize":True}},{"operation":"save"}]:
            req.post_data_json=data
            self.assertFalse(gate.permits(page,req))
        req.post_data_json={"file":"sample"}
        page.url=page.url.replace("R123","R124")
        self.assertFalse(gate.permits(page,req))
