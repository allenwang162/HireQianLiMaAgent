"""Additive discovery schema v1. Business records never live in graph checkpoints."""
from hashlib import sha256
from urllib.parse import urlsplit

from sqlalchemy import JSON, Column, MetaData, String, Table, Text, insert, select, update

from backend.database import now

schema = MetaData()


def table(name, *fields):
    return Table("hqm_" + name, schema, Column("id", String(96), primary_key=True),
                 *(Column(field, Text, index=field in {"job_id", "run_id"}) for field in fields),
                 Column("payload", JSON, nullable=False))


employers = table("employers", "name", "industry", "career_site")
sources = table("job_sources", "employer_id", "provider", "board")
jobs = table("jobs", "employer_id", "provider", "posting_id", "requisition", "availability",
             "first_seen", "last_seen", "description_hash")
aliases = table("job_aliases", "job_id", "url")
observations = table("job_observations", "job_id", "run_id", "observed")
assessments = table("job_assessments", "job_id", "run_id", "version")
applications = table("applications", "job_id", "status", "updated")
events = table("application_events", "job_id", "status", "created")
runs = table("scan_runs", "started", "status", "finished")
evidence = table("verification_evidence", "job_id", "run_id", "checked", "status")
preferences = table("discovery_preferences", "version")
ledger = table("qualification_requests", "job_id", "status")
receipts = table("history_imports", "source", "status")
workflows = table("job_workflows", "job_id")
imports = table("job_imports", "created")
selections = table("resume_selections", "job_id")
versions = table("resume_exports", "job_id", "created")
artifacts = table("resume_files", "job_id")
preparations = table("preparation_events", "job_id", "created")
SEEDS = [
    ("EvolutionIQ", "greenhouse:evolutioniq", "https://job-boards.greenhouse.io/evolutioniq"),
    ("Assured", "ashby:assured", "https://jobs.ashbyhq.com/assured"),
    ("Guidewire", "workday:guidewire", "https://guidewire.wd5.myworkdayjobs.com/external"),
    ("Duck Creek", "workday:duckcreek", "https://duckcreek.wd1.myworkdayjobs.com/duckcreekcareers"),
    ("Sedgwick", "workday:sedgwick", "https://sedgwick.wd1.myworkdayjobs.com/Sedgwick"),
]


def digest(value):
    return sha256(value.encode()).hexdigest()


def put(conn, target, key, payload, **fields):
    values = dict(payload=payload, **fields)
    if not conn.execute(update(target).where(target.c.id == key).values(**values)).rowcount:
        conn.execute(insert(target).values(id=key, **values))


def get(conn, target, key):
    return conn.scalar(select(target.c.payload).where(target.c.id == key))


def register(conn, board, company, site, industry=None, seed=False):
    if get(conn, sources, board):
        return
    provider, token = board.split(":", 1)
    identifier = digest(company.casefold())
    if not get(conn, employers, identifier):
        put(conn, employers, identifier, {"seed":seed}, name=company, industry=industry, career_site=site)
    put(conn, sources, board, {"seed":seed}, employer_id=identifier, provider=provider, board=token)


def initialize(conn):
    schema.create_all(conn)
    for company, board, site in SEEDS:
        register(conn, board, company, site, "Insurance and claims", True)


def normalized(row):
    source, posting = row["board"].split(":", 1)[0], row["id"]
    return dict(job_id=row["key"], employer_id=digest(row["company"].casefold()), employer_name=row["company"],
                ats_provider=source, ats_posting_id=posting, requisition_id=row["req"] or None,
                title=row["title"], department=row.get("department"), description=row["description"] or None,
                location=row["location"], work_arrangement=row["arrangement"], eligible_states=row.get("eligible_states"),
                employment_type=row.get("employment_type"), travel_requirement=row.get("travel_requirement"),
                salary_min=row.get("salary_min"), salary_max=row.get("salary_max"), currency=row.get("currency"),
                pay_period=row.get("pay_period"), posted_date=row["posted"], first_seen=row["first_seen"],
                last_seen=row["last_seen"], discovery_source=row["sources"], official_url=row.get("official_url") or row["url"],
                apply_url=row["url"], verification_status=row["availability"], verified_at=row.get("checked"),
                description_hash=digest(row["description"]) if row["description"] else None)


def persist(conn, run, row):
    job = normalized(row)
    key = row["key"]
    event_id = digest(run + key)
    existing = get(conn, jobs, key)
    if existing:
        job["first_seen"] = existing["first_seen"]
    register(conn, row["board"], row["company"], job["official_url"].rsplit("/",1)[0])
    put(conn, jobs, key, job, employer_id=job["employer_id"], provider=job["ats_provider"],
        posting_id=row["id"], requisition=row["req"] or None, availability=row["availability"],
        first_seen=job["first_seen"], last_seen=row["last_seen"], description_hash=job["description_hash"])
    for url in set([row["url"], job["official_url"]] + row.get("aliases", [])):
        url = urlsplit(url)._replace(query="", fragment="").geturl()
        put(conn, aliases, digest(key + url), {}, job_id=key, url=url)
    put(conn, observations, event_id, job, job_id=key, run_id=run, observed=row["last_seen"])
    put(conn, evidence, event_id, {"entry":row.get("entry"),"reason":row.get("reason"),"url":row["url"]},
        job_id=key, run_id=run, checked=row.get("checked"), status=row["availability"])
    put(conn, assessments, event_id, {k:row.get(k) for k in ("grade","score","breakdown","why","gaps","bucket","reason")},
        job_id=key, run_id=run, version="fit-v2")


def application(conn, key, status, item, event_id):
    if get(conn, events, event_id):
        return
    prior = get(conn, applications, key) or {}
    if prior.get("status") == "REJECTED" and status != "REJECTED":
        return
    stamp = now()
    data = dict(item, status=status, updated=stamp)
    put(conn, applications, key, data, job_id=key, status=status, updated=stamp)
    put(conn, events, event_id, data, job_id=key, status=status, created=stamp)


def report(store):
    with store.engine.connect() as conn:
        recent = conn.scalars(select(applications.c.payload).order_by(applications.c.updated.desc()).limit(20)).all()
        registry = conn.execute(select(employers.c.name, sources.c.provider, sources.c.board,
                                       employers.c.career_site, employers.c.industry).join(
                                       sources, employers.c.id == sources.c.employer_id)).mappings()
        return dict(recent=recent, registry=[dict(r) for r in registry])
