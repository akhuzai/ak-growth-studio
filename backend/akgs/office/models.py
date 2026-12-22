"""Tables of the office. Created on first use (checkfirst), so an update of .py files alone is enough."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..models import Base, utcnow


class Proposal(Base):
    """One finished piece of work or decision waiting for the owner."""
    __tablename__ = "office_proposals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(20))               # idea|collab|setting|hire|edit|rule
    agent: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    reviews: Mapped[list] = mapped_column(JSON, default=list)   # [{by, ok, note, at}]
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)   # new|pending|blocked|approved|done|failed|rejected|expired
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)


class Memory(Base):
    """What the company knows about him and his work. Every line says where it came from."""
    __tablename__ = "office_memory"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)
    topic: Mapped[str] = mapped_column(String(30), index=True)
    statement: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20))             # owner|chat|decision|measured|review
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Decision(Base):
    """Every approval, rejection and edit of the owner, with what it was about. Never deleted: it is the training data."""
    __tablename__ = "office_decisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(20))
    ref: Mapped[str] = mapped_column(String(80), index=True)
    verdict: Mapped[str] = mapped_column(String(20))            # approved|edited|rejected
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str | None] = mapped_column(Text)


class Mission(Base):
    """A task he gave in plain words: the jobs it became and what came out."""
    __tablename__ = "office_missions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    goal: Mapped[str] = mapped_column(Text)
    steps: Mapped[list] = mapped_column(JSON, default=list)     # [{job_id, kind, agent, title, status, result}]
    status: Mapped[str] = mapped_column(String(20), default="running", index=True)   # running|done|failed
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    result: Mapped[str | None] = mapped_column(Text)


class Employee(Base):
    """An employee created by the company itself: a mission, a few tools, a rhythm and a small budget."""
    __tablename__ = "office_employees"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(80), unique=True)
    mission: Mapped[str] = mapped_column(Text)
    tools: Mapped[list] = mapped_column(JSON, default=list)
    every_hours: Mapped[int] = mapped_column(Integer, default=24)
    why: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")   # active|dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    next_run_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    runs: Mapped[int] = mapped_column(Integer, default=0)
    useful: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    goal: Mapped[dict | None] = mapped_column(JSON)            # {metric, target}: measured by code (office/results.py)
    last_result: Mapped[str | None] = mapped_column(Text)


class Report(Base):
    """The director's own findings and actions, and the review of the day."""
    __tablename__ = "office_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(20), default="round")      # round|day
    text: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class Outcome(Base):
    """How one published video did at the same age as his others, who made it, and the likely causes."""
    __tablename__ = "office_outcomes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ref: Mapped[str] = mapped_column(String(80), unique=True)       # instagram:<media id> | youtube:<video id>
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime)
    title: Mapped[str] = mapped_column(Text, default="")
    made_by: Mapped[str] = mapped_column(String(80), default="owner")
    ratio: Mapped[float] = mapped_column(Float)
    age_h: Mapped[int] = mapped_column(Integer)
    views: Mapped[float | None] = mapped_column(Float)
    sample: Mapped[int] = mapped_column(Integer, default=0)
    causes: Mapped[list] = mapped_column(JSON, default=list)
    url: Mapped[str | None] = mapped_column(Text)


class Vector(Base):
    """The meaning of one text (office/knowledge.py), made on this computer."""
    __tablename__ = "office_vectors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ref: Mapped[str] = mapped_column(String(80), unique=True)       # memory:12, chat:88 ...
    sha: Mapped[str] = mapped_column(String(16))
    text: Mapped[str] = mapped_column(Text)
    vec: Mapped[bytes] = mapped_column(LargeBinary)


TABLES = [c.__table__ for c in (Proposal, Memory, Decision, Mission, Employee, Report, Vector, Outcome)]
_ready: set[str] = set()


def ensure(db: Session) -> None:
    url = str(db.get_bind().url)
    if url not in _ready:
        Base.metadata.create_all(db.get_bind(), tables=TABLES, checkfirst=True)
        from sqlalchemy import inspect, text
        if "goal" not in {c["name"] for c in inspect(db.get_bind()).get_columns("office_employees")}:       # made by the first version of the office
            with db.get_bind().begin() as c:
                c.execute(text("ALTER TABLE office_employees ADD COLUMN goal JSON"))
        _ready.add(url)
