"""SQLAlchemy ORM models - the single local database (SQLite, WAL mode).

Conventions
* All timestamps are UTC (naive datetimes stored as UTC). The UI renders Asia/Bahrain.
* Metric values are nullable: NULL means "not available", never zero.
* Anything that came from Instagram, comments, files or AI output is untrusted text.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    type_annotation_map = {dict: JSON, list: JSON}


# --------------------------------------------------------------------------- system
class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Owner(Base):
    __tablename__ = "owner"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    password_hash: Mapped[str] = mapped_column(String(400))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    password_changed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Device(Base):
    """An authorized browser/phone. Sessions belong to devices so they can be revoked."""
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    user_agent: Mapped[str | None] = mapped_column(String(400))
    first_ip: Mapped[str | None] = mapped_column(String(64))
    last_ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    csrf_token: Mapped[str] = mapped_column(String(128))
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class SecurityEvent(Base):
    __tablename__ = "security_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(80))
    severity: Mapped[str] = mapped_column(String(20), default="info")
    ip: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict | None] = mapped_column(JSON)


class SecretRecord(Base):
    """Encrypted credentials (Fernet). The encryption key lives in the OS keychain when
    available, otherwise in a 0600 key file outside the database."""
    __tablename__ = "secrets"
    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    ciphertext: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


# --------------------------------------------------------------------------- instagram
class IGAccount(Base):
    __tablename__ = "ig_accounts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ig_user_id: Mapped[str] = mapped_column(String(64), unique=True)
    username: Mapped[str | None] = mapped_column(String(120))
    name: Mapped[str | None] = mapped_column(String(200))
    profile_picture_url: Mapped[str | None] = mapped_column(Text)
    account_type: Mapped[str | None] = mapped_column(String(40))
    login_type: Mapped[str] = mapped_column(String(20))  # facebook | instagram
    page_id: Mapped[str | None] = mapped_column(String(64))
    token_secret_name: Mapped[str] = mapped_column(String(120))  # reference into SecretRecord
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    granted_scopes: Mapped[list] = mapped_column(JSON, default=list)
    declined_scopes: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(40), default="connected")  # connected|needs_reconnect|disconnected
    connected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime)
    historical_cursor: Mapped[str | None] = mapped_column(Text)
    historical_done: Mapped[bool] = mapped_column(Boolean, default=False)
    followers_count: Mapped[int | None] = mapped_column(Integer)
    media_count: Mapped[int | None] = mapped_column(Integer)


class Capability(Base):
    """Live capability matrix row."""
    __tablename__ = "capabilities"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    status: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Media(Base):
    __tablename__ = "media"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ig_media_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("ig_accounts.id"))
    media_type: Mapped[str | None] = mapped_column(String(40))  # IMAGE|VIDEO|CAROUSEL_ALBUM
    media_product_type: Mapped[str | None] = mapped_column(String(40))  # FEED|REELS|STORY|AD
    caption: Mapped[str | None] = mapped_column(Text)
    permalink: Mapped[str | None] = mapped_column(Text)
    shortcode: Mapped[str | None] = mapped_column(String(64))
    timestamp: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    media_url: Mapped[str | None] = mapped_column(Text)
    media_url_fetched_at: Mapped[datetime | None] = mapped_column(DateTime)
    like_count: Mapped[int | None] = mapped_column(Integer)
    comments_count: Mapped[int | None] = mapped_column(Integer)
    is_trial: Mapped[bool] = mapped_column(Boolean, default=False)
    is_collab: Mapped[bool] = mapped_column(Boolean, default=False)
    is_story: Mapped[bool] = mapped_column(Boolean, default=False)
    audio_type: Mapped[str | None] = mapped_column(String(40))
    children: Mapped[list] = mapped_column(JSON, default=list)
    origin: Mapped[str] = mapped_column(String(20), default="historical")  # historical | new
    discovered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    # analysis
    analysis_status: Mapped[str] = mapped_column(String(30), default="pending")  # pending|running|done|failed|unavailable
    analysis_level: Mapped[str] = mapped_column(String(30), default="none")  # none|metadata|thumbnail|full
    analysis_note: Mapped[str | None] = mapped_column(Text)
    local_asset_id: Mapped[int | None] = mapped_column(ForeignKey("local_assets.id"))
    local_cache_path: Mapped[str | None] = mapped_column(Text)
    thumb_path: Mapped[str | None] = mapped_column(Text)
    phash: Mapped[str | None] = mapped_column(String(32))
    features: Mapped[dict] = mapped_column(JSON, default=dict)
    tags: Mapped[dict] = mapped_column(JSON, default=dict)  # category, vehicle, camera..., each w/ source+verified
    # adaptive polling
    poll_tier: Mapped[str] = mapped_column(String(20), default="new")
    next_metrics_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    next_comments_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    momentum: Mapped[dict] = mapped_column(JSON, default=dict)


class MetricSnapshot(Base):
    __tablename__ = "metric_snapshots"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("ig_accounts.id"), index=True)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media.id"), index=True)
    metric: Mapped[str] = mapped_column(String(80), index=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    breakdown: Mapped[dict | None] = mapped_column(JSON)
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    period: Mapped[str] = mapped_column(String(40), default="lifetime")
    end_time: Mapped[datetime | None] = mapped_column(DateTime)
    captured_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    age_hours: Mapped[float | None] = mapped_column(Float)
    checkpoint: Mapped[str | None] = mapped_column(String(10))
    source: Mapped[str] = mapped_column(String(80), default="instagram_graph_api")
    error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_metric_media_metric_time", "media_id", "metric", "captured_at"),)


class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ig_comment_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media.id"), index=True)
    ig_media_id: Mapped[str | None] = mapped_column(String(64))
    parent_ig_id: Mapped[str | None] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text, default="")
    username: Mapped[str | None] = mapped_column(String(120))  # public username only
    from_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    origin: Mapped[str] = mapped_column(String(20), default="historical")  # historical|live
    via: Mapped[str] = mapped_column(String(20), default="poll")  # poll|webhook|relay
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    # understanding
    language: Mapped[str | None] = mapped_column(String(20))
    dialect: Mapped[str | None] = mapped_column(String(40))
    sentiment: Mapped[str | None] = mapped_column(String(20))
    intent: Mapped[str | None] = mapped_column(String(40), index=True)
    risk: Mapped[str | None] = mapped_column(String(20))
    confidence: Mapped[float | None] = mapped_column(Float)
    classifier: Mapped[str | None] = mapped_column(String(80))
    understanding: Mapped[dict] = mapped_column(JSON, default=dict)
    decision: Mapped[str | None] = mapped_column(String(40), index=True)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    escalation_reason: Mapped[str | None] = mapped_column(Text)
    needs_owner: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    like_status: Mapped[str] = mapped_column(String(20), default="none")  # none|queued|liked|failed|unliked|skipped
    reply_status: Mapped[str] = mapped_column(String(20), default="none")  # none|drafted|queued|posted|failed|cancelled|skipped
    ai_reply_text: Mapped[str | None] = mapped_column(Text)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime)
    process_state: Mapped[str] = mapped_column(String(20), default="new")  # new|processing|done|learning_only


class CommentAction(Base):
    """Every external write to Instagram goes through this table (idempotent, auditable)."""
    __tablename__ = "comment_actions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    comment_id: Mapped[int] = mapped_column(ForeignKey("comments.id"), index=True)
    action: Mapped[str] = mapped_column(String(20))  # like|unlike|reply|hide|unhide
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|done|failed|cancelled
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON)
    ig_object_id: Mapped[str | None] = mapped_column(String(64))
    not_before: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)
    reversible: Mapped[bool] = mapped_column(Boolean, default=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    initiated_by: Mapped[str] = mapped_column(String(20), default="autopilot")  # autopilot|owner


class ReplyRecord(Base):
    """Provenance for every public reply authored by the owner account."""
    __tablename__ = "reply_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ig_comment_id: Mapped[str] = mapped_column(String(64), unique=True)
    parent_ig_id: Mapped[str | None] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text)
    provenance: Mapped[str] = mapped_column(String(20))  # human|ai|ai_removed|unknown
    ai_action_id: Mapped[int | None] = mapped_column(ForeignKey("comment_actions.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime)


# --------------------------------------------------------------------------- voice / knowledge
class VoiceExample(Base):
    """Verified examples of the owner's own public replies (or explicit corrections).
    AI-generated text is never stored here unless the owner explicitly approves it."""
    __tablename__ = "voice_examples"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    comment_text: Mapped[str] = mapped_column(Text)
    reply_text: Mapped[str] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(20))
    intent: Mapped[str | None] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(30))  # human_reply|owner_correction|owner_approved|owner_seed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class VoicePhrase(Base):
    __tablename__ = "voice_phrases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phrase: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(20))  # preferred|disliked|banned
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Lesson(Base):
    __tablename__ = "lessons"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))  # reply_removed|reply_corrected|content|experiment|...
    summary: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence: Mapped[str] = mapped_column(String(20), default="low")
    epistemic: Mapped[str] = mapped_column(String(20), default="observed")  # measured|inferred|hypothesis|observed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)


class Fact(Base):
    """Owner-verified facts (equipment, locations, prices policy, per-media facts).
    Only verified facts may be stated in public replies or captions."""
    __tablename__ = "facts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(120), index=True)  # e.g. camera, mount, location, car
    value: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(String(20), default="global")  # global|media|asset
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media.id"))
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("local_assets.id"))
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    source: Mapped[str] = mapped_column(String(40), default="owner")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# --------------------------------------------------------------------------- local media
class WatchedFolder(Base):
    __tablename__ = "watched_folders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    path: Mapped[str] = mapped_column(Text, unique=True)
    label: Mapped[str | None] = mapped_column(String(200))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    recursive: Mapped[bool] = mapped_column(Boolean, default=True)
    is_publish_folder: Mapped[bool] = mapped_column(Boolean, default=False)  # Restricted Autopilot source
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LocalAsset(Base):
    __tablename__ = "local_assets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("watched_folders.id"))
    path: Mapped[str] = mapped_column(Text, unique=True)
    filename: Mapped[str] = mapped_column(String(400))
    kind: Mapped[str] = mapped_column(String(20))  # video|photo
    ext: Mapped[str] = mapped_column(String(16))
    size: Mapped[int] = mapped_column(Integer)
    mtime: Mapped[float] = mapped_column(Float)
    content_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    phash: Mapped[str | None] = mapped_column(String(32), index=True)
    duplicate_of: Mapped[int | None] = mapped_column(Integer)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime)
    discovered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    status: Mapped[str] = mapped_column(String(30), default="discovered")  # discovered|stable|analyzing|analyzed|failed|missing|unsupported
    status_note: Mapped[str | None] = mapped_column(Text)
    probe: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    analysis_version: Mapped[int] = mapped_column(Integer, default=0)
    recognition: Mapped[dict] = mapped_column(JSON, default=dict)
    tags: Mapped[dict] = mapped_column(JSON, default=dict)
    scores: Mapped[dict] = mapped_column(JSON, default=dict)
    thumb_path: Mapped[str | None] = mapped_column(Text)
    proxy_path: Mapped[str | None] = mapped_column(Text)
    covers: Mapped[list] = mapped_column(JSON, default=list)
    published_media_id: Mapped[int | None] = mapped_column(Integer)
    approved_for_publish: Mapped[bool] = mapped_column(Boolean, default=False)


class EditPreview(Base):
    __tablename__ = "edit_previews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("local_assets.id"), index=True)
    variant: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="queued")
    output_path: Mapped[str | None] = mapped_column(Text)
    ffmpeg_cmd: Mapped[str | None] = mapped_column(Text)
    otio_path: Mapped[str | None] = mapped_column(Text)
    segments: Mapped[list] = mapped_column(JSON, default=list)
    rationale: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    error: Mapped[str | None] = mapped_column(Text)


class GeneratedCaption(Base):
    __tablename__ = "generated_captions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("local_assets.id"))
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media.id"))
    style: Mapped[str] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    generator: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    flags: Mapped[list] = mapped_column(JSON, default=list)


# --------------------------------------------------------------------------- jobs / agents
class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(80), index=True)
    agent: Mapped[str] = mapped_column(String(60))
    priority: Mapped[int] = mapped_column(Integer, default=5, index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)  # queued|running|done|failed|cancelled|blocked
    dedupe_key: Mapped[str | None] = mapped_column(String(200), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=4)
    run_after: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    trigger: Mapped[str] = mapped_column(String(40), default="schedule")  # schedule|event|owner|recovery


class Schedule(Base):
    __tablename__ = "schedules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    job_kind: Mapped[str] = mapped_column(String(80))
    interval_seconds: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_enqueued_at: Mapped[datetime | None] = mapped_column(DateTime)
    next_run_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    priority: Mapped[int] = mapped_column(Integer, default=5)


class ActivityLog(Base):
    """Every row corresponds to an actual recorded operation."""
    __tablename__ = "activity_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    agent: Mapped[str] = mapped_column(String(60), index=True)
    task: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))  # ok|failed|skipped|blocked|info|warn
    source: Mapped[str | None] = mapped_column(String(80))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    result: Mapped[str | None] = mapped_column(Text)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text)
    retry: Mapped[str | None] = mapped_column(String(80))
    job_id: Mapped[int | None] = mapped_column(Integer)
    evidence: Mapped[dict | None] = mapped_column(JSON)
    external_write: Mapped[bool] = mapped_column(Boolean, default=False)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    level: Mapped[str] = mapped_column(String(20), default="info")  # info|action|warning|critical
    kind: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str | None] = mapped_column(Text)
    ref: Mapped[dict | None] = mapped_column(JSON)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), index=True)


class ModelUsage(Base):
    __tablename__ = "model_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(120))
    agent: Mapped[str] = mapped_column(String(60), index=True)
    purpose: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)


class AICache(Base):
    __tablename__ = "ai_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(60))
    response: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_key: Mapped[str] = mapped_column(String(200), unique=True)  # dedupe
    field: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    via: Mapped[str] = mapped_column(String(20))
    processed: Mapped[bool] = mapped_column(Boolean, default=False)


# --------------------------------------------------------------------------- strategy / planning
class StrategyVersion(Base):
    __tablename__ = "strategy_versions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    content: Mapped[dict] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence: Mapped[str] = mapped_column(String(20), default="low")
    expected_outcome: Mapped[str | None] = mapped_column(Text)
    evaluate_on: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|approved|superseded
    author: Mapped[str] = mapped_column(String(40), default="growth_director")


class Idea(Base):
    __tablename__ = "ideas"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(60))  # audience_requests|viral|second_wave|series|trend|event|owner
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new|planned|used|dismissed
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    related_media_id: Mapped[int | None] = mapped_column(Integer)
    related_asset_ids: Mapped[list] = mapped_column(JSON, default=list)


class RequestCluster(Base):
    __tablename__ = "request_clusters"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)
    label: Mapped[str] = mapped_column(String(300))
    mentions: Mapped[int] = mapped_column(Integer, default=0)
    distinct_commenters: Mapped[int] = mapped_column(Integer, default=0)
    examples: Mapped[list] = mapped_column(JSON, default=list)
    first_seen: Mapped[datetime | None] = mapped_column(DateTime)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime)
    genuine: Mapped[bool] = mapped_column(Boolean, default=False)


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    hypothesis: Mapped[str] = mapped_column(Text)
    variable: Mapped[str] = mapped_column(String(60))
    target_metric: Mapped[str] = mapped_column(String(60))
    design: Mapped[str] = mapped_column(String(20), default="observational")  # controlled|observational
    baseline: Mapped[dict] = mapped_column(JSON, default=dict)
    conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    window_days: Mapped[int] = mapped_column(Integer, default=7)
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed|running|completed|abandoned
    media_ids: Mapped[list] = mapped_column(JSON, default=list)
    results: Mapped[dict] = mapped_column(JSON, default=dict)
    limitations: Mapped[str | None] = mapped_column(Text)
    conclusion: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_id: Mapped[int | None] = mapped_column(Integer)
    media_id: Mapped[int | None] = mapped_column(Integer)
    metric: Mapped[str] = mapped_column(String(60))
    horizon_hours: Mapped[int] = mapped_column(Integer, default=72)
    conservative: Mapped[float | None] = mapped_column(Float)
    typical: Mapped[float | None] = mapped_column(Float)
    optimistic: Mapped[float | None] = mapped_column(Float)
    basis: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    actual: Mapped[float | None] = mapped_column(Float)
    evaluated_at: Mapped[datetime | None] = mapped_column(DateTime)


class CalendarItem(Base):
    __tablename__ = "calendar_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    kind: Mapped[str] = mapped_column(String(30), default="post")  # post|shoot|edit|deliverable|event
    stage: Mapped[str] = mapped_column(String(20), default="IDEA")
    date: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    window: Mapped[str | None] = mapped_column(String(60))
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    external_commitment: Mapped[bool] = mapped_column(Boolean, default=False)
    asset_id: Mapped[int | None] = mapped_column(Integer)
    media_id: Mapped[int | None] = mapped_column(Integer)
    idea_id: Mapped[int | None] = mapped_column(Integer)
    sponsor_id: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(40), default="owner")
    plan_id: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PublishItem(Base):
    __tablename__ = "publish_queue"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("local_assets.id"))
    caption: Mapped[str] = mapped_column(Text)
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime)
    mode: Mapped[str] = mapped_column(String(20))  # approved_queue|restricted_autopilot
    approved_by_owner: Mapped[bool] = mapped_column(Boolean, default=False)
    trial: Mapped[bool] = mapped_column(Boolean, default=False)
    trial_graduation: Mapped[str | None] = mapped_column(String(30))
    partnership_sponsor_ids: Mapped[list] = mapped_column(JSON, default=list)
    is_ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    cover_offset_ms: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|uploading|processing|published|failed|cancelled
    container_id: Mapped[str | None] = mapped_column(String(64))
    published_ig_media_id: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # 2.0.27 - the studio ("company") pipeline
    preview_id: Mapped[int | None] = mapped_column(Integer)          # publish this cut instead of the original file
    collaborators: Mapped[list | None] = mapped_column(JSON)         # up to 3 usernames invited as Collab
    user_tags: Mapped[list | None] = mapped_column(JSON)             # usernames tagged in the Reel
    thumb_offset_ms: Mapped[int | None] = mapped_column(Integer)     # 2.0.28: cover frame (ms into the video)


class Production(Base):
    """One video going through the studio: analysis -> best cut -> captions -> collabs -> owner approval."""
    __tablename__ = "productions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("local_assets.id"), index=True)
    stage: Mapped[str] = mapped_column(String(30), default="queued")
    # queued|analyzing|editing|writing|ready|approved|published|rejected|failed
    steps: Mapped[list] = mapped_column(JSON, default=list)          # [{at, employee, step, status, note}]
    best_preview_id: Mapped[int | None] = mapped_column(Integer)     # None = the original file is best
    options: Mapped[list] = mapped_column(JSON, default=list)        # [{preview_id|None, label, why, duration}]
    captions: Mapped[list] = mapped_column(JSON, default=list)       # [{style, text}]
    collaborators: Mapped[list] = mapped_column(JSON, default=list)  # [{username, why}]
    user_tags: Mapped[list] = mapped_column(JSON, default=list)      # [{username, why}]
    suggested_time: Mapped[datetime | None] = mapped_column(DateTime)
    time_note: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    publish_item_id: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Sponsor(Base):
    __tablename__ = "sponsors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    brand: Mapped[str] = mapped_column(String(200))
    ig_username: Mapped[str | None] = mapped_column(String(120))
    campaign: Mapped[str | None] = mapped_column(String(300))
    deliverables: Mapped[list] = mapped_column(JSON, default=list)
    required_tags: Mapped[list] = mapped_column(JSON, default=list)
    deadline: Mapped[datetime | None] = mapped_column(DateTime)
    approved_claims: Mapped[list] = mapped_column(JSON, default=list)
    requirements: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    verified_by_owner: Mapped[bool] = mapped_column(Boolean, default=True)


class TrendItem(Base):
    __tablename__ = "trend_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="article")  # article|audio|event|hashtag
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    summary: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    __table_args__ = (UniqueConstraint("source", "title", name="uq_trend_source_title"),)


class Competitor(Base):
    __tablename__ = "competitors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(120), unique=True)
    added_by: Mapped[str] = mapped_column(String(20), default="owner")
    last_checked: Mapped[datetime | None] = mapped_column(DateTime)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), default="pending")


class EventItem(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(200))
    uid: Mapped[str] = mapped_column(String(300), unique=True)
    title: Mapped[str] = mapped_column(String(400))
    start: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    end: Mapped[datetime | None] = mapped_column(DateTime)
    location: Mapped[str | None] = mapped_column(String(300))
    url: Mapped[str | None] = mapped_column(Text)
    shooting_plan: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DailyBrief(Base):
    __tablename__ = "daily_briefs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[str] = mapped_column(String(10), unique=True)  # YYYY-MM-DD Bahrain
    content: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    generator: Mapped[str] = mapped_column(String(60), default="deterministic")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    role: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    grounding: Mapped[dict | None] = mapped_column(JSON)
