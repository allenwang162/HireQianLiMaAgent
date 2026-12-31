"""Deterministic answer selection for recognized application questions."""
import re
from urllib.parse import urlsplit

from fastapi import HTTPException

from backend.extraction import candidates
from backend.schemas import ReviewInput

QUESTIONS = {
    "delivery": "Describe how agentic coding practices have changed the way you design, develop, and support feature delivery. What processes do you follow today, and where have agentic approaches changed the way you work?",
    "quality": "When AI agents generate much of the code, how do you make sure it's tested and production-ready? Share one specific practice you use and why.",
    "azure": "Describe a production application you shipped on Azure that you personally owned or led. What business problem did it solve, which Azure services and programming language did you use, and what was the result?",
    "first": "Legal First Name", "last": "Legal Last Name",
    "pronouns": "Preferred Pronouns", "pronunciation": "Name Pronunciation",
    "linkedin": "LinkedIn Profile", "github": "GitHub Profile",
    "portfolio": "Other Website / Portfolio",
    "motivation": "What made you decide to apply?",
    "story": "We know resumes only tell part of the story. Choose one to share with us (150 words max)",
}
LABELS = {label.lower(): key for key, label in QUESTIONS.items()}
LABELS.update({"linkedin url": "linkedin", "linkedin profile url": "linkedin",
               "github url": "github", "portfolio website": "portfolio",
               "pronouns": "pronouns", "website / portfolio": "portfolio"})
WRITTEN = {"motivation", "story", "quality", "delivery", "azure"}
LINKS = {"linkedin", "github", "portfolio"}
BLANK = "[Leave blank]"


def recognize(label):
    return LABELS.get(" ".join(label.lower().strip(" *:").split()))


def scope(key, job):
    return "Posting " + job["board"] + "/" + job["id"] if key in WRITTEN else "Application profile"


def validate(key, text):
    text = text.strip()
    if text == BLANK:
        return text
    if not text or len(text) > (2000 if key in WRITTEN else 500):
        raise HTTPException(422, "Enter an answer or choose Leave blank.")
    if key == "story" and len(text.split()) > 150:
        raise HTTPException(422, "Keep the story within 150 words.")
    if key in LINKS:
        try:
            u = urlsplit(text)
            valid = (u.scheme == "https" and re.fullmatch(r"[a-z0-9.-]+[.][a-z]{2,}", u.netloc, re.I)
                     and not u.query and not u.fragment and not re.search(r"[\s\\]", text))
            if key == "linkedin":
                valid = valid and u.hostname in ("linkedin.com", "www.linkedin.com") and re.fullmatch(
                    r"/in/[\w-]+/?", u.path)
            if key == "github":
                valid = valid and u.hostname in ("github.com", "www.github.com") and re.fullmatch(
                    r"/[\w-]+/?", u.path)
        except ValueError:
            valid = False
        if not valid:
            raise HTTPException(422, "Use a public HTTPS profile URL without tracking parameters.")
    return text


def remember(store, job, key, text):
    answer = validate(key, text)
    payload = dict(question=QUESTIONS[key], answer=answer, applicability=scope(key, job))
    pending = store.add_record("answer", payload, {"type": "application_chat", "field": key})
    store.review("answer", pending["record_id"], ReviewInput(expected_revision=1, decision="approved"))


def answers(state, item):
    store = state.career
    result = {}
    parts = item.contact.get("name", "").split()
    if len(parts) == 2:
        result.update(first=parts[0], last=parts[1])
    facts = [r["payload"]["text"] for r in store.records("fact") if r["status"] == "approved"]
    try:
        header = [line for line, _ in candidates(state.resume_store.active_document(), limit=8)]
    except Exception:
        header = []
    for key in LINKS:
        found = set()
        for line in header + facts:
            if key == "portfolio" and not re.match(r"^(?:portfolio|personal website)\s*:", line, re.I):
                continue
            for url in re.findall(r"(?:https://|(?:www\.)?(?:linkedin|github)\.com/)[^\s|,]+", line, re.I):
                try:
                    found.add(validate(key, url if url.startswith("https://") else "https://"+url))
                except HTTPException:
                    continue
        if len(found) == 1:
            result[key] = found.pop()
    seen = set()
    for row in store.records("answer"):
        data = row["payload"]
        key = recognize(data["question"])
        if not key or key in seen or data.get("applicability") != scope(key, item.job):
            continue
        if row["status"] == "pending":
            continue
        seen.add(key)
        if row["status"] == "approved":
            try:
                result[key] = validate(key, data["answer"])
            except HTTPException:
                result.pop(key, None)
    return result
