"""SQLAlchemy storage: primary private embedded SQLite; optional legacy PostgreSQL.

Schema v1 is non-destructive bootstrap; future schema changes require migrations.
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

from backend.schemas import Profile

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


class Conflict(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


class CareerStore:
    def __init__(self, private_dir: Path, database_url: str = ""):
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
                if current != 1:
                    raise RuntimeError("Unsupported career database schema; migration required.")
            else:
                version.create(conn)
                conn.execute(insert(version).values(id=1, version=1))
            metadata.create_all(conn)
            if conn.scalar(select(profile.c.id).where(profile.c.id == 1)) is None:
                conn.execute(insert(profile).values(id=1, payload=Profile().model_dump(mode="json")))

    def close(self):
        self.engine.dispose()

    def get_profile(self):
        with self.engine.connect() as conn:
            return Profile.model_validate(conn.scalar(select(profile.c.payload).where(profile.c.id == 1)))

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
