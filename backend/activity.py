"""Local operational history. No arbitrary messages, URLs, headers or payloads."""
from hashlib import sha256
from time import monotonic

from sqlalchemy import Column, Integer, String, Table, delete, insert, select
from sqlalchemy.exc import SQLAlchemyError

from backend.database import metadata, now

events = Table(
    "hqm_activity", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("time", String(40), nullable=False),
    Column("source", String(16), nullable=False),
    Column("level", String(12), nullable=False),
    Column("action", String(100), nullable=False),
    Column("result", String(64), nullable=False),
    Column("run", String(16), nullable=False),
    Column("ms", Integer),
)
LIMIT = 10000
ACTIONS = set("""
BLOCKED_POST BLOCKED_PUT BLOCKED_PATCH BLOCKED_DELETE BLOCKED_OTHER
TAB_SELECTION WORKDAY_WRITE dashboard request registration takeover continue answer upload observation
NORMALIZE_URL RESOLVE_JOB VERIFY_IDENTITY FETCH_DESCRIPTION CHECK_HISTORY
MATCH_EVIDENCE TAILOR_RESUME VALIDATE_PDF OPEN_APPLICATION CLASSIFY_FORM AUTOFILL
REVIEW_READY WAIT_OWNER
""".split())
RESULTS = set("""
DRAFT_SCOPE DRAFT_ROUTE DRAFT_ID DRAFT_FORMAT DRAFT_BODY DRAFT_UNBOUND
scanfile attachments resume contactinformation parse upload save validate jobapplication scan_received
started stopped failed completed paused received allowed blocked unknown
destination page_origin frame redirect query site format gesture document_changed
no_request other once remember remember_edit checked skip
TAB_SAME TAB_SWITCHED TAB_PAUSED TAB_UNAVAILABLE TAB_MULTIPLE TAB_PINNED TAB_RECHECK TAB_REDIRECT TAB_POPUP
ROUTE_BOUND ROUTE_CONFIRMED BACK_EXACT BACK_ALIAS BACK_CONTROL BACK_ABSENT PAGE_ERROR REFRESH_ONCE WORKDAY_WRITE LOOKUP DRAFT ATTACHMENT OTHER POSTING MANUAL CHOOSE CONTACT UPLOAD OPEN RESOLVED RESOLVING AWAITING_APPROVAL
FIELDS_CHECKED STEP_CHANGED LOGIN_REQUIRED CAPTCHA_REQUIRED CLOSED ALREADY_APPLIED
IDENTITY_MISMATCH TIMEOUT BROWSER_UNAVAILABLE CHECK_TRANSFER FORM_HELP FIELD_HELP
EMPLOYER_UNVERIFIED HOST_UNAVAILABLE ACCESS_BLOCKED RESOLUTION_ERROR
UNKNOWN_QUESTION REVIEW_READY
""".split())


class Activity:
    def __init__(self, store, endpoints=()):
        self.engine = store.engine if store.backend == "sqlite" else None
        self.endpoints = frozenset(endpoints)
        self.missed = 0

    def record(self, source, action, result, thread=None, started=None, level="info"):
        if self.engine is None:
            return
        # Only framework route names and fixed event codes can enter storage.
        if source not in {"agent", "system", "browser"} or level not in {"info", "warning", "error"}:
            return
        if action not in ACTIONS and not (source == "system" and action in self.endpoints):
            action = "request"
        if isinstance(result, int) and 100 <= result <= 599:
            result = f"HTTP {result}"
        elif result not in RESULTS:
            result = "unknown"
        run = sha256(thread.encode()).hexdigest()[:12] if thread else ""
        ms = max(0, round((monotonic() - started)*1000)) if started is not None else None
        try:
            with self.engine.begin() as conn:
                conn.exec_driver_sql("PRAGMA busy_timeout=100")
                try:
                    row = conn.execute(insert(events).values(
                        time=now(), source=source, level=level, action=action,
                        result=result, run=run, ms=ms,
                    ))
                    key = row.inserted_primary_key[0]
                    if key > LIMIT:
                        conn.execute(delete(events).where(events.c.id <= key - LIMIT))
                finally:
                    conn.exec_driver_sql("PRAGMA busy_timeout=5000")
        except SQLAlchemyError:
            # A failed diagnostic write must never cause a second browser action.
            self.missed += 1

    def recent(self):
        if self.engine is None:
            return []
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(events).order_by(events.c.id.desc())).mappings()]
