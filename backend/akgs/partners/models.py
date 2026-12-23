"""Tables of the partnerships section. Created on first use (checkfirst), so an update of .py files alone is enough."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String, Text, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from ..models import Base, utcnow

# queued: known name, website not examined yet. unverified: the website could not be proven to be theirs (never shown as an opportunity)
STAGES = ("queued", "unverified", "found", "later", "contacted", "talking", "accepted", "shipping", "received", "completed", "rejected", "blacklisted", "partner")


class Company(Base):
    __tablename__ = "partner_companies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    name: Mapped[str] = mapped_column(String(160))
    key: Mapped[str] = mapped_column(String(160), index=True)           # name without Inc / Global / Official ...
    domain: Mapped[str | None] = mapped_column(String(160), unique=True)
    handles: Mapped[list] = mapped_column(JSON, default=list)           # instagram names, lower case
    category: Mapped[str] = mapped_column(String(30), default="other")
    stage: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    before: Mapped[str | None] = mapped_column(String(20))              # stage before "later" / "blacklisted"
    source: Mapped[str] = mapped_column(Text, default="")               # where the company was found
    score: Mapped[int] = mapped_column(Integer, default=0)
    reasons: Mapped[list] = mapped_column(JSON, default=list)           # [{text, points}]
    data: Mapped[dict] = mapped_column(JSON, default=dict)              # facts from its own website, each with the page it came from
    examined_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(Text)


class Letter(Base):
    """Every message of a conversation, also the ones he threw away."""
    __tablename__ = "partner_letters"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    kind: Mapped[str] = mapped_column(String(12))                       # first|followup|answer|in
    status: Mapped[str] = mapped_column(String(12), default="draft", index=True)   # draft|approved|sending|sent|unsure|failed|dropped|in
    address: Mapped[str | None] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    message_id: Mapped[str | None] = mapped_column(String(300), index=True)
    reply_to: Mapped[str | None] = mapped_column(String(300))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    how: Mapped[str | None] = mapped_column(String(10))                 # mail|hand
    info: Mapped[dict] = mapped_column(JSON, default=dict)              # analysis of an answer, warnings, error


class Event(Base):
    __tablename__ = "partner_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(Integer, index=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    who: Mapped[str] = mapped_column(String(10))                        # owner|app|company
    text: Mapped[str] = mapped_column(Text)


def ensure(db: Session) -> None:
    """Asked every time (a restored backup may not have these tables) and made on this session's own connection, so a write in progress never blocks it."""
    from ..office.models import ensure as office
    office(db)
    if db.execute(text("SELECT 1 FROM sqlite_master WHERE type='table' AND name='partner_events'")).first() is None:
        Base.metadata.create_all(db.connection(), tables=[Company.__table__, Letter.__table__, Event.__table__], checkfirst=True)
