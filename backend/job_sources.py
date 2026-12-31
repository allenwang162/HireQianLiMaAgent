"""Read-only provider adapters. Never fetch a search result or redirect verbatim."""
import json
import re
import time
from html import unescape
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

HOSTS = {"greenhouse": "job-boards.greenhouse.io", "lever": "jobs.lever.co", "ashby": "jobs.ashbyhq.com"}
SITES = {"LinkedIn Jobs": "linkedin.com/jobs", "Indeed": "indeed.com", "HiringCafe": "hiring.cafe",
         "Built In": "builtin.com/jobs", "Employer sites": "(site:job-boards.greenhouse.io OR site:jobs.lever.co OR site:jobs.ashbyhq.com OR site:myworkdayjobs.com OR site:dayforcehcm.com)"}


def fetch(url, *, params=None, headers=None, page=False, binary=False):
    data = bytearray()
    start = time.monotonic()
    with httpx.stream("GET", url, params=params, headers=headers, timeout=8, follow_redirects=False) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes(65536):
            data.extend(chunk)
            if len(data) > 32_000_000 or time.monotonic() - start > 18:
                raise ValueError("Response limit")
    if binary:
        return bytes(data)
    return data.decode("utf-8") if page else json.loads(data)


def search(key, site, query):
    scope = site if site.startswith("(") else "site:" + site
    data = fetch("https://api.search.brave.com/res/v1/web/search",
                 params={"q": scope + " " + query, "count": 10}, headers={"X-Subscription-Token": key})
    return data.get("web", {}).get("results", [])


def board_from_link(url):
    parsed = urlsplit(url)
    # Temporal uses the Ashby posting UUID on its branded careers pages.
    if parsed.scheme == "https" and parsed.netloc == "temporal.io":
        posting = re.fullmatch(r"/careers/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/?", parsed.path, re.I)
        if posting:
            return "ashby:temporal", posting[1].lower()
    for source, host in HOSTS.items():
        match = re.fullmatch(r"/([a-zA-Z0-9_-]{1,60})/(?:jobs/)?([a-zA-Z0-9-]{1,64})(?:/apply|/application)?/?", parsed.path)
        if parsed.scheme == "https" and parsed.netloc == host and match:
            return source + ":" + match[1], match[2]


def pay(item):
    salary = item.get("salaryRange") or {}
    if salary.get("min") is not None and salary.get("max") is not None:
        return f"{salary.get('currency', '')} {salary['min']:,}–{salary['max']:,} {salary.get('interval', '')}".strip()
    return (item.get("compensation") or {}).get("compensationTierSummary") or None


def normalize(board, item):
    provider, token = board.split(":")
    identifier = str(item["id"])
    if not re.fullmatch(r"[a-zA-Z0-9-]{1,64}", identifier):
        raise ValueError
    base = f"https://{HOSTS[provider]}/{token}/"
    if provider == "greenhouse":
        url = base + "jobs/" + identifier
        link = item["absolute_url"]
        location = item["location"]["name"]
    else:
        url = base + identifier + ("/apply" if provider == "lever" else "/application")
        link = item["applyUrl"]
        location = item.get("location") or item.get("categories", {}).get("location")
    title = (item.get("text") if provider == "lever" else item.get("title"))
    if not title or not title.strip() or not location or not location.strip():
        raise ValueError
    if item.get("isListed") is False:
        return
    if link.split("?")[0] != url:
        return
    desc = item.get("descriptionPlain") or item.get("content") or ""
    if provider == "lever":
        desc += " " + " ".join(section.get("content","") for section in item.get("lists", []))
    salary = item.get("salaryRange") or {}
    dept = item.get("department") or (item.get("categories") or {}).get("department")
    if not dept and item.get("departments"):
        dept = item["departments"][0].get("name")
    return dict(board=board, id=identifier, title=title.strip(), company=item.get("company_name") or token,
                department=dept, employment_type=item.get("employmentType") or (item.get("categories") or {}).get("commitment"),
                salary_min=salary.get("min"), salary_max=salary.get("max"), currency=salary.get("currency"),
                pay_period=salary.get("interval"), official_url=url if provider=="greenhouse" else base+identifier,
                location=location, arrangement=item.get("workplaceType"), url=url, pay=pay(item),
                req=str(item.get("requisition_id") or item.get("requisitionId") or ""),
                posted=item.get("first_published") or item.get("publishedAt"),
                deadline=item.get("application_deadline"), description=re.sub("<[^>]+>", " ", unescape(desc)))


def listings(board):
    provider, token = board.split(":")
    if provider not in HOSTS or not re.fullmatch("[a-zA-Z0-9_-]{1,80}", token):
        raise ValueError
    if provider == "greenhouse":
        items = fetch(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"})["jobs"]
    elif provider == "ashby":
        items = fetch(f"https://api.ashbyhq.com/posting-api/job-board/{token}", params={"includeCompensation": "true"})["jobs"]
    else:
        items = []
        for offset in range(0, 1000, 100):
            batch = fetch(f"https://api.lever.co/v0/postings/{token}",
                          params={"mode": "json", "limit": 100, "skip": offset})
            items.extend(batch)
            if len(batch) < 100:
                break
        else:
            raise ValueError("Board exceeds scan limit")
    rows = {}
    skipped = 0
    for item in items:
        try:
            row = normalize(board, item)
            if row:
                rows[row["id"]] = row
            else:
                skipped += 1
        except (ValueError, TypeError, KeyError, AttributeError):
            skipped += 1
    return list(rows.values()), skipped


def verify(row):
    if not all(row[k] for k in ("company", "title", "location")):
        return False
    if row["deadline"]:
        end = datetime.fromisoformat(row["deadline"])
        if end.replace(tzinfo=end.tzinfo or timezone.utc) <= datetime.now(timezone.utc):
            row["availability"] = "CLOSED"
            return False
    page = fetch(row["url"], page=True)
    if re.search(r"no longer accepting applications|job is no longer available|posting has expired", page, re.I):
        row["availability"] = "CLOSED"
        return False
    if row["board"].startswith("workday:"):
        job = structured_job(page)
        return (row["url"] in page and job["identifier"]["value"] == row["req"]
                and unescape(job["title"]) == row["title"] and job["hiringOrganization"]["name"] == row["company"])
    if row["board"].startswith("dayforce:"):
        return bool(re.search(r'<(?:a|button)\b(?![^>]*disabled)[^>]*>\s*Apply(?: now)?\s*<', page, re.I)
                    and unescape(row["title"]) in unescape(page))
    if row["board"].startswith("ashby:"):
        # Ashby renders the form in JS. Require the exact listed posting on its application route.
        pattern = r'"id"\s*:\s*"' + re.escape(row["id"]) + r'"\s*,\s*"title"\s*:'
        match = re.search(pattern, page)
        if not match or json.JSONDecoder().raw_decode(page[match.end():].lstrip())[0] != row["title"]:
            return False
        posting = json.JSONDecoder().raw_decode(page[page.rfind("{", 0, match.start()):])[0]
        return posting.get("isListed") is True
    if row["board"].startswith("greenhouse:"):
        # Only copy a range when the employer labels it as compensation.
        text = " ".join(unescape(re.sub("<[^>]*>", " ", page)).split())
        match = re.search(r"(?:base (?:pay|salary)|annual (?:salary|compensation)|salary range)[^$]{0,140}(\$[\d,]+(?:\.\d+)?[kK]?\s*(?:-|–|to)\s*\$[\d,]+(?:\.\d+)?[kK]?(?:\s*USD)?)", text, re.I)
        if match:
            row["pay"] = match[1]
            if match[0].lower().startswith("base"):
                row["base_pay"] = match[0]
    if not re.search(r'<form\b[^>]*\bid=["\']application-form["\']', page, re.I):
        return False
    text = " ".join(unescape(re.sub("<[^>]*>", " ", page)).split())
    explicit = re.search(r"\b(?:requisition|req)(?: id| number)?\s*[:#]\s*([a-z0-9_-]+)",text,re.I)
    if explicit and row.get("req") and explicit[1].casefold() != row["req"].casefold():
        return False
    row["entry"] = "FORM"
    return bool(re.search(r"(?<!\w)" + re.escape(" ".join(row["title"].split())) + r"(?!\w)",text))


def employer_page(url):
    """Allow only known public posting paths. Drop all tracking parameters."""
    parsed = urlsplit(url)
    if parsed.scheme != "https" or len(url) > 1000:
        return
    host, path = parsed.netloc, parsed.path
    if re.fullmatch(r"[a-z0-9-]+\.wd[0-9]{1,2}\.myworkdayjobs\.com", host) and re.fullmatch(
        r"/(?:[a-z]{2}-[A-Z]{2}/)?[\w-]+/job/(?:[\w-]+/)?[\w-]+_[\w-]+", path
    ):
        return "workday", "https://" + host + path
    if host == "jobs.dayforcehcm.com" and re.fullmatch(r"/[\w-]+/[\w-]+/jobs/[0-9]+", path):
        return "dayforce", "https://" + host + path


def structured_job(page):
    data = re.search(r'<script type="application/ld\+json">(.+?)</script>', page, re.S)
    if not data:
        raise ValueError
    job = json.loads(data[1])
    if job["@type"] != "JobPosting":
        raise ValueError
    return job


def employer_listing(url):
    provider, link = employer_page(url)
    page = fetch(link, page=True)
    parts = urlsplit(link)
    if provider == "workday":
        job = structured_job(page)
        req = str(job["identifier"]["value"])
        if not parts.path.endswith("_" + req):
            raise ValueError
        locations = job["jobLocation"]
        if isinstance(locations, dict):
            locations = [locations]
        location = " · ".join(place["address"]["addressLocality"] for place in locations)
        salary = job.get("baseSalary") or {}
        values = salary.get("value") or {}
        base = pay({"salaryRange":dict(currency=salary.get("currency",""), min=values.get("minValue"),
                                        max=values.get("maxValue"), interval=values.get("unitText",""))})
        return dict(official_url=link, employment_type=job.get("employmentType"), salary_min=values.get("minValue"),
                    salary_max=values.get("maxValue"), currency=salary.get("currency"), pay_period=values.get("unitText"),
                    board="workday:" + parts.netloc.split(".")[0], id=req, req=req,
                    title=unescape(job["title"]), company=job["hiringOrganization"]["name"],
                    posted=job.get("datePosted"), deadline=job.get("validThrough"), location=location,
                    description=unescape(job.get("description", "")), arrangement=job.get("jobLocationType"),
                    pay=base, base_pay="Base salary " + base if base and values.get("unitText") == "YEAR" else None,
                    url=link + "/apply")
    identifier = parts.path.split("/")[-1]
    start = page.index('{"jobPostingId":' + identifier + ',')
    job = json.JSONDecoder().raw_decode(page[start:])[0]
    if job["isInternal"] or not job.get("jobApplicationTemplateId") or job["postingStatus"] != 1:
        raise ValueError
    company = parts.path.split("/")[1]
    return dict(board="dayforce:" + company, company=company, id=identifier, req=str(job["jobReqId"]),
                title=job["jobTitle"], location=" · ".join(p["formattedAddress"] for p in job["postingLocations"]),
                description="", arrangement=None, posted=job.get("postingStartTimestampUTC"),
                deadline=job.get("postingExpiryTimestampUTC"), pay=None, url=link)
