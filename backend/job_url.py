"""URL-001. Parse posting identities without contacting a provider."""

import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urljoin

from fastapi import HTTPException

LINKEDIN = {"linkedin.com", "www.linkedin.com", "m.linkedin.com"}


def public_url(value):
    if not value or len(value) > 4096 or re.search(r"[\x00-\x20\x7f\\]", value):
        raise ValueError
    u = urlsplit(value)
    host = u.hostname or ""
    if (
        u.scheme != "https"
        or u.netloc.lower() != host
        or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host
        )
        or host.endswith((".local", ".localhost", ".internal", ".home.arpa"))
        or ("linkedin" in host and host not in LINKEDIN)
        or re.search(r"%0[ad]|%5c", u.path, re.I)
    ):
        raise ValueError
    return u._replace(netloc=host)


def normalize(value):
    try:
        u = public_url(value)
        args = parse_qsl(u.query, keep_blank_values=True, max_num_fields=128)
        if u.hostname in LINKEDIN:
            match = re.fullmatch(r"/jobs/view/([1-9][0-9]{0,19})/?", u.path)
            ids = [v for k, v in args if k == "currentJobId"]
            if match:
                if ids and ids != [match[1]]:
                    raise ValueError
                job_id = match[1]
            elif (
                re.fullmatch(r"/jobs/(?:search|search-results)(?:/[\w-]+)*/?", u.path)
                and len(ids) == 1
                and re.fullmatch(r"[1-9][0-9]{0,19}", ids[0])
            ):
                job_id = ids[0]
            else:
                raise ValueError
            return f"https://www.linkedin.com/jobs/view/{job_id}/"
        keep = [
            (k, v)
            for k, v in args
            if k in {"gh_jid", "jobId", "currentJobId", "jk"}
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", v)
        ]
        return u._replace(query=urlencode(keep), fragment="").geturl()
    except ValueError:
        raise HTTPException(
            422, "Use a public HTTPS posting link with a valid job ID."
        ) from None


def destination(base, href):
    u = public_url(urljoin(base, href))
    if u.hostname in LINKEDIN and u.path.rstrip("/") == "/safety/go":
        links = [
            v
            for k, v in parse_qsl(u.query, keep_blank_values=True, max_num_fields=64)
            if k == "url"
        ]
        if len(links) != 1:
            raise ValueError
        u = public_url(links[0])
    if u.hostname in LINKEDIN:
        raise ValueError
    return u._replace(fragment="").geturl()


def classify(url, easy=False):
    host = public_url(url).hostname
    if host in LINKEDIN:
        return "linkedin_easy_apply" if easy else "linkedin"
    if re.fullmatch(r"[\w-]+\.wd\d+\.myworkdayjobs\.com", host):
        return "workday"
    return {
        "jobs.ashbyhq.com": "ashby",
        "job-boards.greenhouse.io": "greenhouse",
        "boards.greenhouse.io": "greenhouse",
        "jobs.lever.co": "lever",
    }.get(host, "generic")
