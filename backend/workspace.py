"""Local onboarding and opt-in, read-only Greenhouse discovery."""
import json
import re
import time
from threading import Lock
from urllib.parse import urlsplit

import httpx

from backend.extraction import candidates
from backend.schemas import Board


def contact_draft(resumes, active):
    path = resumes.versions / active["id"] / ("resume." + active["format"])
    try:
        lines = candidates(path)
    except Exception:
        lines = []
    result = {"name": "", "preferred_name": "", "email": "", "phone": ""}
    for index, (line, _) in enumerate(lines[:12]):
        if index == 0 and re.fullmatch(r"[^\W\d_]+(?:[ ’'.-][^\W\d_]+){1,3}", line):
            result["name"] = line
        preferred = re.fullmatch(r"preferred name\s*:\s*([^@|,;:]{1,100})", line, re.I)
        if preferred and not result["preferred_name"]:
            result["preferred_name"] = preferred.group(1).strip()
        email = re.search(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", line)
        phone = re.search(r"(?<!\w)\+?\(?\d[\d ().-]{7,22}\d(?!\w)", line)
        if email and not result["email"]:
            result["email"] = email.group()
        if phone and not result["phone"] and 10 <= len(re.sub(r"\D", "", phone.group())) <= 15:
            result["phone"] = phone.group()
    return dict(result, resume_id=active["id"], readable=bool(lines))


def get_setup(store, resumes, models):
    active = resumes.active()
    state = models.status()
    chosen = store.setting("model_choice")
    if not chosen and state["provider"] != "offline" and state["chat_ready"]:
        chosen = state["provider"]
    review = store.setting("contact:" + active["id"]) if active else None
    reviewed = bool(active and review and review["resume_id"] == active["id"])
    return {"home": "models" if not chosen else "resume" if not reviewed else "apply",
            "model_choice": chosen, "reviewed": reviewed, "resume": active,
            "board": store.setting("board"), "status": state}


def published_jobs(token):
    url = f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs"
    body = bytearray()
    with httpx.stream("GET", url, timeout=10, follow_redirects=False) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes(chunk_size=65536):
            body.extend(chunk)
            if len(body) > 8_000_000:
                raise ValueError
    data = json.loads(body)
    rows = {}
    for job in data["jobs"]:
        identifier = str(job["id"])
        title = job["title"].strip()
        if not re.fullmatch(r"[0-9]{1,32}", identifier) or not title:
            raise ValueError
        link = job.get("absolute_url") or ""
        parsed = urlsplit(link)
        # Do not turn arbitrary employer URLs or redirects into clickable actions.
        safe = (parsed.scheme == "https" and parsed.netloc in
                {"boards.greenhouse.io", "job-boards.greenhouse.io", "job-boards.eu.greenhouse.io"}
                and parsed.path == f"/{token}/jobs/{identifier}")
        rows[identifier] = {"id": identifier, "title": title[:300],
                            "location": (job.get("location") or {}).get("name") or "Location unknown",
                            "company": job.get("company_name") or token,
                            "url": parsed._replace(query="", fragment="").geturl() if safe else None}
    return list(rows.values())


def mark_target_titles(result, targets):
    """Annotate literal target titles without dropping postings or assigning a fit score."""
    jobs = []
    for row in result["jobs"]:
        title = row["title"].casefold()
        matched = next((t for t in targets if re.search(r"(?<!\w)" + re.escape(t.casefold()) + r"(?!\w)", title)), None)
        jobs.append(dict(row, target_role=matched))
    return dict(result, jobs=jobs)


class Discovery:
    def __init__(self, store):
        self.store = store
        self.lock = Lock()
        self.last_attempt = 0
        self.result = None

    def configure(self, value: Board):
        with self.lock:
            if value.token != self.store.setting("board"):
                self.store.save_setting("board", value.token)
                self.result = None
                self.last_attempt = 0

    def refresh(self):
        with self.lock:
            token = Board(token=self.store.setting("board")).token
            if not token:
                return {"jobs": [], "board": None}
            if self.last_attempt and time.monotonic() - self.last_attempt < 60:
                if self.result is None:
                    raise ValueError
                return self.result
            self.last_attempt = time.monotonic()
            self.result = None
            rows = published_jobs(token)
            rows.sort(key=lambda row: row["title"].casefold())
            result = self.store.save_postings(token, rows)
            result["jobs"].sort(key=lambda row: row["first_seen"], reverse=True)
            self.result = dict(result, board=token)
            return self.result
