"""SQLAlchemy storage: primary private embedded SQLite; optional legacy PostgreSQL.

Schema v2 adds workspace preferences and posting history without rewriting v1 records.
"""
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import os

from sqlalchemy import (
    JSON, Column, Integer, MetaData, String, Table, Text, UniqueConstraint,
    create_engine, insert, select, update, func,
)
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError

from backend.schemas import ContactReview, PreferenceReview, Profile

metadata = MetaData()
version = Table("hqm_schema", metadata, Column("id", Integer, primary_key=True), Column("version", Integer, nullable=False))
profile = Table("hqm_profile", metadata, Column("id", Integer, primary_key=True), Column("payload", JSON, nullable=False))
memory = Table(
    "hqm_memory", metadata,
    Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("record_id", String(32), nullable=False), Column("kind", String(16), nullable=False),
    Column("revision", Integer, nullable=False), Column("status", String(16), nullable=False),
    Column("payload", JSON, nullable=False), Column("source", JSON, nullable=False),
    Column("created_at", String(40), nullable=False),
    UniqueConstraint("record_id", "revision"),
)
chat = Table(
    "hqm_chat", metadata, Column("sequence", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(32), unique=True, nullable=False), Column("message", Text, nullable=False),
    Column("reply", Text, nullable=False), Column("mode", String(16), nullable=False),
    Column("created_at", String(40), nullable=False),
)


workspace = Table("hqm_workspace", metadata, Column("name", String(64), primary_key=True),
                  Column("value", JSON, nullable=False))
postings = Table("hqm_postings", metadata, Column("board", String(80), primary_key=True),
                 Column("external_id", String(32), primary_key=True), Column("details", JSON, nullable=False),
                 Column("first_seen", String(40), nullable=False), Column("last_seen", String(40), nullable=False))


class Conflict(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


class CareerStore:
    def __init__(self, private_dir: Path, database_url: str = ""):
        self.private_dir = private_dir
        if database_url:
            url = make_url(database_url)
            if url.get_backend_name() != "postgresql":
                raise ValueError("DATABASE_URL must be PostgreSQL; leave empty for private embedded storage.")
            # Use psycopg v3 explicitly, including for the conventional postgresql:// form.
            url = url.set(drivername="postgresql+psycopg")
            self.engine = create_engine(url, hide_parameters=True, pool_pre_ping=True,
                                        connect_args={"connect_timeout": 5})
            self.backend = "postgresql"
        else:
            file = private_dir.resolve() / "career.sqlite3"
            private_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(file, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(fd)
            if os.name == "posix":
                file.chmod(0o600)
            self.engine = create_engine(URL.create("sqlite+pysqlite", database=str(file)), hide_parameters=True,
                                        connect_args={"timeout": 5})
            self.backend = "sqlite"

    def initialize(self):
        # Check existing version before creating any new schema objects; never silently downgrade.
        from sqlalchemy import inspect
        with self.engine.begin() as conn:
            if inspect(conn).has_table(version.name):
                current = conn.scalar(select(version.c.version).where(version.c.id == 1))
                if current not in (1, 2):
                    raise RuntimeError("Unsupported career database schema; migration required.")
            else:
                current = 2
                version.create(conn)
                conn.execute(insert(version).values(id=1, version=current))
            if current == 1:
                # Idempotent additive migration. Advance the marker only after both tables exist.
                workspace.create(conn, checkfirst=True)
                postings.create(conn, checkfirst=True)
                conn.execute(update(version).where(version.c.id == 1).values(version=2))
            metadata.create_all(conn)
            from backend.opportunities import initialize
            initialize(conn)
            if conn.scalar(select(profile.c.id).where(profile.c.id == 1)) is None:
                conn.execute(insert(profile).values(id=1, payload=Profile().model_dump(mode="json")))

    def setting(self, name):
        with self.engine.connect() as conn:
            return conn.scalar(select(workspace.c.value).where(workspace.c.name == name))

    def save_setting(self, name, value):
        with self.engine.begin() as conn:
            if not conn.execute(update(workspace).where(workspace.c.name == name).values(value=value)).rowcount:
                conn.execute(insert(workspace).values(name=name, value=value))

    def claim_analysis(self, request):
        """Consume a queued consent once, even across multiple dashboard processes."""
        with self.engine.begin() as conn:
            if self.backend == "sqlite":
                conn.exec_driver_sql("BEGIN IMMEDIATE")
            row = workspace.c.name == "analysis"
            current = conn.scalar(select(workspace.c.value).where(row).with_for_update())
            if current != request or current["state"] != "waiting":
                return False
            conn.execute(update(workspace).where(row).values(value=dict(current, state="attempted")))
            return True

    def confirm_onboarding(self, review):
        """Save the reviewed version and only the three editable preference fields together."""
        name = "contact:" + review.resume_id
        value = ContactReview.model_validate(review.model_dump(include=set(ContactReview.model_fields))).model_dump()
        with self.engine.begin() as conn:
            if "preferred_name" not in review.model_fields_set:
                previous = conn.scalar(select(workspace.c.value).where(workspace.c.name == name))
                value["preferred_name"] = (previous or {}).get("preferred_name", "")
            if review.preferences is not None:
                if self.backend == "sqlite":
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
                row = conn.scalar(select(profile.c.payload).where(profile.c.id == 1).with_for_update())
                current = Profile.model_validate(row)
                fields = set(PreferenceReview.model_fields)
                if review.expected is None or current.model_dump(include=fields) != review.expected.model_dump():
                    raise Conflict
                updated = current.model_copy(update=review.preferences.model_dump())
                conn.execute(update(profile).where(profile.c.id == 1).values(payload=updated.model_dump()))
            if not conn.execute(update(workspace).where(workspace.c.name == name).values(value=value)).rowcount:
                conn.execute(insert(workspace).values(name=name, value=value))

    def save_postings(self, board, rows):
        checked = now()
        with self.engine.begin() as conn:
            old = dict(conn.execute(select(postings.c.external_id, postings.c.first_seen)
                                    .where(postings.c.board == board)).all())
            for row in rows:
                key = row["id"]
                values = dict(details=row, last_seen=checked)
                if key in old:
                    conn.execute(update(postings).where(postings.c.board == board,
                                 postings.c.external_id == key).values(**values))
                else:
                    conn.execute(insert(postings).values(board=board, external_id=key, first_seen=checked, **values))
        return {"checked": checked, "jobs": [dict(row, first_seen=old.get(row["id"], checked),
                new=row["id"] not in old) for row in rows]}

    def close(self):
        self.engine.dispose()

    def get_profile(self):
        with self.engine.connect() as conn:
            return Profile.model_validate(conn.scalar(select(profile.c.payload).where(profile.c.id == 1)))

    def change_salary(self, expected, salary):
        """Compare and swap the profile so stale tabs cannot silently replace newer answers."""
        with self.engine.begin() as conn:
            data = conn.scalar(select(profile.c.payload).where(profile.c.id == 1).with_for_update())
            if data.get("compensation", "") != expected:
                return False
            stmt = update(profile).where(profile.c.id == 1)
            if conn.dialect.name == "sqlite":
                stmt = stmt.where(profile.c.payload == data)
            return bool(conn.execute(stmt.values(payload=dict(data, compensation=salary))).rowcount)

    def put_profile(self, value: Profile):
        with self.engine.begin() as conn:
            conn.execute(update(profile).where(profile.c.id == 1).values(payload=value.model_dump(mode="json")))
        return value

    def add_record(self, kind: str, payload: dict, source: dict):
        values = dict(record_id=uuid4().hex, kind=kind, revision=1, status="pending",
                      payload=payload, source=source, created_at=now())
        with self.engine.begin() as conn:
            conn.execute(insert(memory).values(**values))
        return values

    def resolve_question(self, key, payload, source):
        record_id = uuid4().hex if payload else None
        try:
            with self.engine.begin() as conn:
                conn.execute(insert(workspace).values(name=key, value=record_id or "skipped"))
                if payload:
                    conn.execute(insert(memory).values(record_id=record_id, kind="fact", revision=1,
                                 status="pending", payload=payload, source=source, created_at=now()))
        except IntegrityError:
            raise Conflict from None
        return dict(record_id=record_id)

    def add_comparison(self, snapshot, batch):
        """Pin the original source index and its pending comparison records atomically."""
        key = "career:v1:" + snapshot["base"]
        with self.engine.begin() as conn:
            if conn.scalar(select(workspace.c.name).where(workspace.c.name == key)) is None:
                conn.execute(insert(workspace).values(name=key, value=snapshot))
            for payload, source in batch:
                conn.execute(insert(memory).values(record_id=uuid4().hex, kind="fact", revision=1,
                             status="pending", payload=payload, source=source, created_at=now()))
        return len(batch)

    def records(self, kind: str, history: bool = False):
        with self.engine.connect() as conn:
            query = select(memory).where(memory.c.kind == kind)
            if not history:
                latest = (select(memory.c.record_id, func.max(memory.c.revision).label("rev"))
                          .where(memory.c.kind == kind).group_by(memory.c.record_id).subquery())
                query = query.join(latest, (memory.c.record_id == latest.c.record_id) &
                                   (memory.c.revision == latest.c.rev))
            return [dict(row) for row in conn.execute(query.order_by(memory.c.sequence.desc())).mappings()]

    def review(self, kind, record_id, request):
        try:
            with self.engine.begin() as conn:
                row = conn.execute(select(memory).where(memory.c.kind == kind, memory.c.record_id == record_id)
                                   .order_by(memory.c.revision.desc()).limit(1)).mappings().first()
                if row is None:
                    raise LookupError
                if row["revision"] != request.expected_revision:
                    raise Conflict
                payload = dict(row["payload"])
                if request.correction is not None:
                    payload["text" if kind == "fact" else "answer"] = request.correction
                source = dict(row["source"])
                if kind == "fact":
                    if "role_link" in request.model_fields_set:
                        source["role_link"] = request.role_link.model_dump() if request.role_link else None
                    elif payload != row["payload"] or request.decision != "approved":
                        source["role_link"] = None
                source["owner_reviewed"] = True
                values = dict(record_id=record_id, kind=kind, revision=row["revision"] + 1,
                              status=request.decision, payload=payload, source=source, created_at=now())
                conn.execute(insert(memory).values(**values))
                return values
        except IntegrityError:
            raise Conflict from None

    def history(self, limit=30):
        with self.engine.connect() as conn:
            rows = conn.execute(select(chat).order_by(chat.c.sequence.desc()).limit(limit)).mappings()
            return [dict(r) for r in reversed(list(rows))]

    def save_turn(self, run_id, message, reply, mode):
        values = dict(run_id=run_id, message=message, reply=reply, mode=mode, created_at=now())
        with self.engine.begin() as conn:
            conn.execute(insert(chat).values(**values))
        return values
