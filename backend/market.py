"""Local lead selection from the Job Board Aggregator public daily snapshot (CC BY-NC 4.0).
Riley Dorrington, https://github.com/Riley-Dorrington/job-board-aggregator
No snapshot data establishes a verified job, date or compensation.
"""
import gzip
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx

from backend import job_sources as sources
from backend.fit import clean, mentions

ROOT = "https://riley-dorrington.github.io/job-board-data/data/chunks/"


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value)
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def chunk(name):
    if not re.fullmatch(r"jobs_chunk_\d{1,4}\.json\.gz", name):
        raise ValueError("Invalid chunk")
    compressed = sources.fetch(ROOT + name, binary=True)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(32_000_001)
    if len(raw) > 32_000_000:
        raise ValueError("Chunk too large")
    return json.loads(raw)


def discover(fit, cutoff, previous):
    manifest = sources.fetch(ROOT + "jobs_manifest.json")
    version = manifest["last_updated"]
    if not timestamp(version) or not 0 < len(manifest["chunks"]) <= 120:
        raise ValueError("Invalid snapshot")
    if previous and timestamp(version) <= timestamp(previous):
        return [], previous, 0, 0
    targets = set(clean(" ".join(fit.profile.target_roles)).split())
    targets -= {"of", "in", "and", "the", "for", "to", "a"}
    day = datetime.fromtimestamp(cutoff, timezone.utc).date().isoformat()

    def shortlist(name):
        found = []
        try:
            for lead in chunk(name):
                if not isinstance(lead, dict) or lead.get("ats") not in {"Greenhouse", "Ashby", "Workday"}:
                    continue
                if max(str(lead.get("first_seen") or ""), str(lead.get("updated_at") or ""))[:10] < day:
                    continue
                title = clean(str(lead.get("title") or ""))
                tokens = set(title.split())
                if targets and not tokens.intersection(targets):
                    continue
                url = str(lead.get("url") or "")
                ref = sources.board_from_link(url)
                page = sources.employer_page(url) if not ref else None
                if not ref and not page:
                    continue
                loc = clean(str(lead.get("location") or ""))
                senior = any(mentions(t, title) for t in fit.prefs.leadership_titles)
                tech = any(mentions(t, title) for t in fit.prefs.technical)
                relevant = bool(tokens & {"ai", "ml", "llm", "agentic", "architect", "genai"})
                remote = bool(lead.get("remote") or "remote" in loc)
                domestic = bool(re.search(r"\b(us|united states|usa|u s)\b", loc))
                priority = (tech, relevant and senior, len(tokens & targets) >= 2, senior, domestic, remote,
                            str(lead.get("first_seen", "")))
                found.append((priority, ref[0] if ref else page[1]))
        except (httpx.HTTPError, OSError, EOFError, ValueError, TypeError, AttributeError):
            return None
        return found

    leads = []
    missing = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        for results in pool.map(shortlist, manifest["chunks"]):
            if results is None:
                missing += 1
            else:
                leads.extend(results)
    if missing == len(manifest["chunks"]):
        raise ValueError("Index unavailable")
    leads.sort(key=lambda item: item[0], reverse=True)
    # Bound downstream requests by relevant leads, never by a named employer list.
    refs = list(dict.fromkeys(ref for _, ref in leads[:150]))
    return refs, previous if missing else version, len(leads), missing
