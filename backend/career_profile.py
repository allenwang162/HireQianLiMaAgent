"""ONB-007, RES-018/019. Local master profile and owner-controlled evidence intake."""
from hashlib import sha256
from io import BytesIO
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, StrictBool
from pypdf import PdfReader

from backend.extraction import candidates
from backend.resume_store import ResumeStore
from backend.rewriting import CONTACT
from backend.schemas import FactInput, Input, ShortText, Text
from backend.database import Conflict
from backend.tailoring import reflow


class Citation(Input):
    document: ShortText
    page: int = Field(ge=1, le=20)
    quote: ShortText


class Proposal(FactInput):
    scope: ShortText
    classification: Literal["new", "conflict"] = "new"
    references: list[Citation] = Field(min_length=1, max_length=6)
    baseline: list[int] = Field(default_factory=list, max_length=4)


# ONB-007. Source text is data. Only locally authored questions reach the owner.
MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
         r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
DATE = rf"(?:(?:{MONTH}\.?\s+|(?:0?[1-9]|1[0-2])/)?(?:19|20)\d{{2}})"
EMPLOYMENT = re.compile(
    rf"(?P<name>.+?)(?:\s*\|\s*|\s+)(?P<dates>{DATE}\s*(?:to|[-–—])\s*(?:present|current|now|{DATE}))$", re.I)
SECTIONS = {
    "Summary": {"professional summary", "summary", "professional profile", "career summary", "profile"},
    "Skills": {"skills", "technical skills", "core technical expertise", "technical expertise",
               "core competencies", "expertise", "technologies"},
    "Experience": {"professional experience", "experience", "work experience", "employment history",
                   "career history", "employment", "professional background"},
    "Projects": {"projects", "selected projects", "key projects", "achievements", "accomplishments"},
    "Education and credentials": {"education", "education and certifications", "certifications",
                                  "licenses", "credentials"},
}
ACTION = re.compile(r"\b(?:built|developed|created|designed|implemented|managed|led|improved|"
                    r"delivered|coordinated|supported|reduced|increased|maintained|launched|worked)\b", re.I)
QUESTIONS = {
    "tools": "Which tools or methods did you personally use for this work?",
    "impact": "What changed as a result of your work? A specific example is enough.",
    "scope": "What did you personally lead or deliver, and who used it?",
    "example": "Can you describe a project where you applied one of these skills?",
    "role": "What was your role here, and what was your main contribution?",
}


def question_plan(profile):
    """Ask about missing context on up to three distinct passages."""
    choices = []
    for p in profile["passages"]:
        text = p["text"]
        if p["kind"] == "skill":
            topic = "example"
        elif p["kind"] == "employer":
            if any(r["index"] == p["index"] and r["title"] for r in profile["roles"]):
                continue
            topic = "role"
        elif p["kind"] == "experience":
            if re.search(r"\b(?:led|managed|supported|coordinated|worked)\b", text, re.I):
                topic = "scope"
            elif not re.search(r"\b(?:using|with|via|through|in Python|in Java)\b", text, re.I):
                topic = "tools"
            elif not re.search(r"\d|\b(?:reduced|increased|improved|saved|resulting)\b", text, re.I):
                topic = "impact"
            else:
                continue
        else:
            continue
        choices.append(dict(id=str(p["index"]), topic=topic, prompt=QUESTIONS[topic],
                            passage=p, resume_id=profile["base"]))
    selected = {}
    for q in sorted(choices, key=lambda q: q["topic"] in {"example", "role"}):
        selected.setdefault(q["topic"], q)
    return list(selected.values())[:3]


def base_profile(store, base=None):
    """Project immutable body passages into roles. Never mark extracted text approved."""
    base = base or store.active()
    if not base:
        return dict(base=None, roles=[], passages=[])
    path = store.versions / base["id"] / ("resume." + base["format"])
    try:
        raw = candidates(path, limit=301, preserve=True)
        if len(raw) > 300:
            raise ValueError
        lines = reflow(raw)
    except Exception:
        raise HTTPException(422, "Could not index this résumé. Try a text-based file of up to 300 lines.") from None
    roles, passages = [], []
    group = role = None
    for i, (text, locator) in enumerate(lines):
        label, _, detail = text.partition(":")
        section = next((name for name, labels in SECTIONS.items() if label.strip().lower() in labels), None)
        if section:
            group, role = section, None
            if not detail.strip():
                continue
            text = detail.strip()
        if CONTACT.search(text) or re.search(r"\b(?:address|passport|password|ssn|date of birth|api key)\b", text, re.I):
            continue
        bullet = text.startswith(("•", "\uf0b7", "-", "▪"))
        heading = EMPLOYMENT.fullmatch(text) if not bullet and group in (None, "Experience") else None
        if heading and not ACTION.match(text):
            group = "Experience"
            name = heading["name"].strip(" |,–—-")
            employer, _, title = name.partition("|")
            role = dict(employer=employer.strip(), dates=heading["dates"], title=title.strip(), index=i)
            roles.append(role)
            kind = "employer"
        elif (role and not role["title"] and i == role["index"] + 1 and not bullet
              and len(text.split()) <= 10 and not ACTION.search(text) and not text.endswith(".")):
            role["title"] = text
            kind = "title"
        elif group == "Skills":
            kind = "skill"
        elif group == "Education and credentials":
            kind = "credential"
        elif group in ("Experience", "Projects") or ACTION.search(text):
            kind = "experience"
        elif group:
            kind = "summary"
        else:
            continue
        passages.append(dict(index=i, text=text, locator=locator, section=group or "Experience",
                             kind=kind, employer=role["employer"] if role else None))
    profile = dict(base=base["id"], roles=roles, passages=passages)
    if not passages:
        profile["warning"] = "No career sections found. Add facts in Agent chat or try a text-based résumé."
    return profile


def index_upload(state, record):
    try:
        profile = base_profile(state.resume_store, record)
        profile["questions"] = question_plan(profile)
    except HTTPException as exc:
        profile = dict(base=record["id"], roles=[], passages=[], questions=[], warning=exc.detail)
    state.career.save_setting("career:v1:" + record["id"], profile)


def remaining(state, profile):
    questions = [q for q in profile.get("questions", [])
                 if not state.career.setting("clarify:" + q["resume_id"] + ":" + q["id"])]
    if len(questions) < 2:
        return questions
    # Prefer passages cited by the consented role suggestions. No additional model request.
    suggestions = state.career.setting("suggestions:" + profile["base"]) or {}
    evidence = [role["evidence"] for role in suggestions.get("roles", []) if role.get("evidence")]
    return sorted(questions, key=lambda q: next(
        (i for i, line in enumerate(evidence) if line in q["passage"]["text"]), len(evidence)))


class Clarification(Input):
    resume_id: ShortText
    question_id: ShortText
    answer: Text | None = None
    skip: StrictBool = False


def clarify(state, value):
    active = state.resume_store.active()
    if not active or active["id"] != value.resume_id:
        raise HTTPException(409, "The résumé changed. Reopen Agent chat.")
    profile = state.career.setting("career:v1:" + active["id"])
    question = next((q for q in (profile or {}).get("questions", []) if q["id"] == value.question_id), None)
    if not question:
        raise HTTPException(409, "Reopen Agent chat for the current question.")
    if value.skip == bool(value.answer) or (value.answer and CONTACT.search(value.answer)):
        raise HTTPException(422, "Enter one career fact without contact details or choose Skip.")
    key = "clarify:" + active["id"] + ":" + question["id"]
    payload = None
    if value.answer:
        if any(normalized(r["payload"]["text"]) == normalized(value.answer)
               for r in state.career.records("fact") if r["status"] != "rejected"):
            raise HTTPException(409, "This fact is already recorded. Skip or provide another detail.")
        payload = dict(category="accomplishment" if question["topic"] == "impact" else "experience",
                       text=value.answer)
    source = dict(type="career_chat", resume_id=active["id"], question=question,
                  scope=question["passage"]["employer"], locator=question["passage"]["locator"])
    try:
        return state.career.resolve_question(key, payload, source)
    except Conflict:
        raise HTTPException(409, "Already answered or skipped. Reopen Agent chat.") from None


def verified_role(record, base, headings):
    """Explicit owner link, or an unambiguous employer named in a reviewed comparison."""
    source = record.get("source", {})
    if not base or record["status"] != "approved" or not source.get("owner_reviewed"):
        return None
    if "role_link" in source:
        link = source["role_link"] or {}
        if link.get("base") == base and link.get("index") in headings:
            return link["index"]
        return None
    if source.get("type") != "comparison" or source.get("resume_id") != base:
        return None
    scope = normalized(source.get("scope") or "")
    matches = [i for i, employer in headings.items()
               if normalized(employer) == scope or normalized(employer).startswith(scope + " ")]
    if not scope or len(matches) != 1:
        return None
    names = [scope]
    alias = "".join(word[0] for word in scope.split())
    if len(alias) >= 3:
        names.append(alias)
    text = normalized(record["payload"]["text"])
    if any(text.startswith("at " + name + ",") for name in names):
        return matches[0]
    return None


def master_profile(state):
    active = state.resume_store.active()
    profile = state.career.setting("career:v1:" + active["id"]) if active else None
    if profile is None:
        profile = base_profile(state.resume_store)
    profile["questions"] = remaining(state, profile)
    records = state.career.records("fact")
    profile["approved"] = [r for r in records if r["status"] == "approved"]
    headings = {role["index"]: role["employer"] for role in profile["roles"]}
    for record in profile["approved"]:
        record["role_index"] = verified_role(record, profile["base"], headings)
    profile["pending"] = sorted(
        [r for r in records if r["status"] == "pending" and
         r["source"]["type"] in {"comparison", "career_chat"}],
        key=lambda r: (r["source"].get("classification") != "conflict", r["source"].get("order", -1)))
    return profile


def normalized(text):
    return " ".join(text.casefold().split()).rstrip(".")


def propose_chat(career, fact):
    if CONTACT.search(fact.text):
        raise HTTPException(422, "Leave contact details out of career facts.")
    for record in career.records("fact"):
        if record["status"] != "rejected" and normalized(record["payload"]["text"]) == normalized(fact.text):
            if record["status"] == "pending" and record["source"]["type"] not in {"comparison", "career_chat"}:
                raise HTTPException(409, "Already awaiting review in Career evidence.")
            return record
    return career.add_record("fact", fact.model_dump(), {"type": "career_chat"})


def stage_comparison(state, base_id, documents, proposals):
    """Local intake only. Validate the entire curated batch before writing any proposal."""
    profile = base_profile(state.resume_store)
    if not base_id or base_id != profile["base"]:
        raise ValueError("Original resume changed")
    original = {p["index"]: p for p in profile["passages"]}
    pages, hashes = {}, {}
    for name, content in documents.items():
        ResumeStore.validate_file("reference.pdf", content)
        pdf = PdfReader(BytesIO(content))
        if pdf.is_encrypted or len(pdf.pages) > 20:
            raise ValueError("Unsupported reference")
        pages[name] = [normalized(page.extract_text() or "") for page in pdf.pages]
        hashes[name] = sha256(content).hexdigest()
    seen = {normalized(p["text"]) for p in original.values()}
    seen.update(normalized(r["payload"]["text"]) for r in state.career.records("fact", history=True))
    batch = []
    for order, proposal in enumerate(proposals):
        refs = []
        for ref in proposal.references:
            source = pages.get(ref.document, [])
            if (ref.page > len(source) or len(normalized(ref.quote)) < 5
                    or normalized(ref.quote) not in source[ref.page-1] or CONTACT.search(ref.quote)):
                raise ValueError(f"Check reference for item {order + 1}")
            refs.append(dict(**ref.model_dump(), checksum=hashes[ref.document]))
        if (CONTACT.search(proposal.text) or any(i not in original for i in proposal.baseline)
                or (proposal.classification == "conflict" and not proposal.baseline)):
            raise ValueError(f"Check comparison item {order + 1}")
        key = normalized(proposal.text)
        if key in seen:
            continue
        seen.add(key)
        batch.append((dict(category=proposal.category, text=proposal.text),
                      dict(type="comparison", resume_id=base_id, scope=proposal.scope, order=order,
                           classification=proposal.classification, references=refs,
                           baseline=[original[i] for i in proposal.baseline])))
    if state.resume_store.active()["id"] != base_id:
        raise ValueError("Original resume changed")
    return state.career.add_comparison(profile, batch)
