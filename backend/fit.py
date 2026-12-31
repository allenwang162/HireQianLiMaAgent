"""Local qualitative comparison. Preferences, résumé mentions and approved facts are distinct."""
from datetime import datetime, timezone
import re

from pydantic import BaseModel, Field

from backend.extraction import candidates


class Priorities(BaseModel):
    technical: list[str] = Field(default_factory=list)
    leadership_titles: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=list)
    base_floor: int | None = Field(default=None,ge=0,le=10000000)
    remote_country: str = ""
    hybrid_city: str = ""
    home_state: str = Field(default="",max_length=64)


ALIASES = {
    "agentic ai": r"agentic(?: ai| systems?| workflows?| platforms?)?|ai agents?|multi agent|llm agents?",
    "langgraph": r"lang ?graph",
    "mcp": r"mcp|model context protocol",
    "ai platform": r"(?:ai|ml|machine learning|llm|generative ai) (?:platforms?|infrastructure)|platforms? for ai",
    "governance": r"(?:(?:ai|llm|model|agent) (?:governance|guardrails|safety)|responsible ai)",
    "evaluation": r"(?:llm|model|ai|agent|agentic) eval(?:s|uation|uations)?|evals|evaluation (?:frameworks?|harnesses?|pipelines?)",
    "healthcare": r"health ?care|health tech|clinical systems?",
    "claims management": r"claims (?:management|processing|administration|handling|automation)|insurance claims",
    "insurance": r"insurance|insurtech|underwriting",
}


def clean(text):
    return re.sub(r"[^\w+#]+", " ", text.casefold()).strip()


def mentions(label, text):
    term = clean(label)
    pattern = ALIASES.get(term, re.escape(term))
    if term in ("governance", "evaluation") and re.search(r"\b(ai|llm|agentic|langgraph|mcp)\b", text):
        pattern += r"|" + term + "s?"
    return bool(term and re.search(r"\b(?:" + pattern + r")\b", text))


def resume_text(resumes):
    try:
        path = resumes.active_document() if resumes else None
        return " ".join(text for text, _ in candidates(path)) if path else ""
    except Exception:
        return ""  # A failed extraction grants no evidence.


def base_band(row, floor):
    if not floor:
        return "unknown"
    # Only use labeled USD base compensation. Never treat OTE or equity as base.
    text = row.get("base_pay") or " ".join([row.get("pay") or "", row["description"]])
    number = r"([0-9][\d,]*(?:\.\d+)?\s*[kK]?)"
    amount = r"(?:USD\s*|\$)\s*" + number
    match = re.search(r"\bbase (?:salary|pay)\b([^$]{0,65}?)" + amount +
                      r"(?:\s*(?:-|–|—|to)\s*(?:USD\s*|\$)?\s*" + number + r")?", text, re.I)
    if not match or re.search(r"\b(?:CAD|AUD|OTE|hourly|monthly|bonus|equity|total)\b", match[1], re.I):
        return "unknown"
    context = text[match.start():match.end()+15]
    if re.search(r"\b(?:CAD|AUD|hour|month|hourly|monthly|hr)\b", context, re.I):
        return "unknown"
    if "USD" not in context.upper() and not re.search(r"\b(?:US|USA|United States|U\.S\.)\b", row["location"], re.I):
        return "unknown"

    def dollars(value):
        value = value.strip().replace(",", "").lower()
        return float(value.rstrip("k")) * (1000 if value.endswith("k") else 1)

    low, high = dollars(match[2]), dollars(match[3] or match[2])
    if low < 1000 and match[3] and match[3].lower().endswith("k"):
        low *= 1000
    if not 10000 <= low <= high <= 10000000:
        return "unknown"
    if low >= floor:
        return "meets"
    return "overlaps" if high >= floor else "below"


def location_band(row, prefs):
    location = clean(row["location"] + " " + (row["arrangement"] or ""))
    country = prefs.remote_country
    us = country == "US" and re.search(r"\b(?:us|u s|united states|usa)\b", location)
    if "hybrid" in location and prefs.hybrid_city and mentions(prefs.hybrid_city, location):
        return "hybrid"
    if (us or (country and mentions(country, location))) and re.search(r"\b(remote|telecommute)\b", location):
        if not re.search(r"\b(hybrid|on site|not remote|no remote)\b", location):
            return "remote"
    return "other"


def posted_time(value):
    try:
        date = datetime.fromisoformat(value)
        stamp = (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp()
        return stamp if stamp <= datetime.now(timezone.utc).timestamp() else 0
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


class Fit:
    def __init__(self, profile, priorities, facts, resume):
        self.profile = profile
        self.prefs = priorities
        approved = [f["payload"] for f in facts if f["status"] == "approved"]
        self.approved = clean(" ".join(item["text"] for item in approved))
        for fact in facts:
            if fact["status"] == "rejected":
                resume = resume.replace(fact["payload"]["text"], "")
        self.resume = clean(resume)
        self.skills = [item["text"] for item in approved if item["category"] == "skill" and len(item["text"]) <= 70]
        self.industries = priorities.industries or profile.industries
        self.confirmed = {t for t in priorities.technical if mentions(t, self.approved)}
        self.provisional = {t for t in priorities.technical if t not in self.confirmed and mentions(t, self.resume)}

    def evaluate(self, row):
        title = clean(row["title"])
        text = clean(re.sub("<[^>]*>", " ", row["title"] + " " + row["description"]))
        fields = " ".join([row["company"], row["title"], row["location"], row["arrangement"] or ""]).casefold()
        if any(x.casefold() in fields for x in self.profile.exclusions if x):
            return False
        themes = [t for t in self.prefs.technical if mentions(t, text)]
        confirmed = [t for t in themes if t in self.confirmed]
        provisional = [t for t in themes if t in self.provisional]
        other = [t for t in themes if t not in confirmed + provisional]
        skills = [s for s in self.skills if mentions(s, text)]
        leadership = any(mentions(t, title) for t in self.prefs.leadership_titles)
        hands_on = bool(re.search(r"\b(hands on|write code|coding|implement|build|develop|code reviews?)\b", text))
        leads = bool(re.search(r"\b(lead|mentor|technical leadership|technical direction|technical strategy|architect)\b", text))
        target = next((r for r in self.profile.target_roles if mentions(r, title)), None)
        engineering = bool(re.search(r"\b(engineer|architect|developer|scientist|technical|platform|ai|ml)\b", title))
        if self.profile.target_roles and not target and not (engineering and (themes or leadership or skills)):
            tokens = set(title.split())
            if not any(len(tokens & set(clean(role).split())) >= 2 for role in self.profile.target_roles):
                return False

        reasons = []
        if confirmed:
            reasons.append("Approved experience: " + ", ".join(confirmed))
        if provisional:
            reasons.append("Résumé mentions (unreviewed): " + ", ".join(provisional))
        if other:
            reasons.append("Posting mentions, experience unconfirmed: " + ", ".join(other))
        if skills:
            reasons.append("Approved skills: " + ", ".join(skills[:3]))
        if not themes and not skills:
            reasons.append("No clear technical overlap")
        if leadership or target:
            reasons.append("Preferred senior title" if leadership else "Target role: " + target)
        reasons.append("Hands-on leadership signals" if hands_on and leads else "Hands-on leadership unclear")
        domain = re.split(r"\b(?:benefits|employee benefits|equal opportunity|what we offer)\b", text)[0]
        domain = re.sub(r"\b(?:medical|health|life|vision|dental|disability) insurance\b", "", domain)
        industry = [t for t in self.industries if mentions(t, clean(row["company"] + " " + row["title"]) + " " + domain)]
        if industry:
            reasons.append("Industry overlap: " + ", ".join(industry[:3]))
        location = location_band(row, self.prefs)
        if not self.prefs.remote_country and not self.prefs.hybrid_city:
            if any(mentions(v, clean(row["location"])) for v in self.profile.locations):
                location = "preferred"
                reasons.append("Preferred location")
            if any(mentions(v, clean(fields)) for v in self.profile.work_arrangements):
                location = "preferred"
                reasons.append("Preferred work arrangement")
        if location == "remote":
            reasons.append("Remote in preferred country")
        elif location == "hybrid":
            reasons.append("Hybrid in preferred city")
        elif self.prefs.remote_country:
            reasons.append("Preferred location unconfirmed")

        # Compare qualitative bands in owner priority order. Later preferences never offset earlier ones.
        supported = confirmed + provisional
        technical = (bool(supported), len(supported) > 1, bool(confirmed), bool(skills),
                     bool(themes), len(themes) > 1)
        employer = any(clean(c) == clean(row["company"]) for c in self.profile.companies)
        role = (leadership and hands_on and leads, leadership, hands_on and leads, bool(target), employer)
        row["_fit"] = (technical, role, bool(industry))
        row["_location"] = (location in ("remote", "preferred"), location == "hybrid")
        row["_reasons"] = reasons
        return True

    def order(self, row):
        base = base_band(row, self.prefs.base_floor)
        pay = (base == "meets", base == "overlaps", base != "below")
        if self.prefs.base_floor:
            comment = {"meets":"Base meets target", "overlaps":"Only part of base range meets target",
                       "below":"Base below target", "unknown":"Base salary unconfirmed"}[base]
            row["why"] = " · ".join(row["_reasons"] + [comment])
        else:
            row["why"] = " · ".join(row["_reasons"])
        return (*row["_fit"], pay, row["_location"], posted_time(row["posted"]), row.get("new", False))
