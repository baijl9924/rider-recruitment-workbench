"""SQLAlchemy ORM models aligned with Shared Interface Contract v1."""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False, default="上海市")
    district: Mapped[str] = mapped_column(String(64), nullable=False, default="浦东新区")
    address: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    open_quota: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    daily_slot_capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    slot_hours_json: Mapped[str] = mapped_column(
        Text, nullable=False, default='["09:30","11:00","14:00","15:30","17:00"]'
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Recruiter(Base):
    __tablename__ = "recruiters"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    emp_no: Mapped[str] = mapped_column(String(32), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="recruiter")
    city: Mapped[str] = mapped_column(String(64), nullable=False, default="上海市")
    region: Mapped[str] = mapped_column(String(64), nullable=False, default="浦东新区")
    station_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("stations.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    assigned_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class RoutingRule(Base):
    __tablename__ = "routing_rules"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False)  # by_station | by_region | round_robin
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    station_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("stations.id"), nullable=True)
    region: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recruiter_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    cursor_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Candidate(Base):
    __tablename__ = "candidates"

    # Contract v1 canonical fields
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    name_token: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    phone_token: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    birth_ym: Mapped[str | None] = mapped_column(String(16), nullable=True)
    area_text: Mapped[str | None] = mapped_column(String(128), nullable=True)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False, default="undecided")
    has_ebike: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    start_text: Mapped[str | None] = mapped_column(String(128), nullable=True)
    experience_text: Mapped[str | None] = mapped_column(String(256), nullable=True)
    health_cert: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    source_channel: Mapped[str] = mapped_column(String(64), nullable=False, default="qr_scan")
    station_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("stations.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="new", index=True)
    consent_version: Mapped[str | None] = mapped_column(String(32), nullable=True, default="v1.0")
    consent_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retention_until: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    # Workbench display & operational metadata (strictly masked PII only, zero plaintext!)
    name_masked: Mapped[str] = mapped_column(String(64), nullable=False, default="**")
    phone_masked: Mapped[str] = mapped_column(String(32), nullable=False, default="138****0000")
    city: Mapped[str] = mapped_column(String(64), nullable=False, default="上海市")
    assigned_recruiter_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    intent_score: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    ai_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dialog_highlights_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    handoff_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    hired_confirmed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CandidateFieldEdit(Base):
    __tablename__ = "candidate_field_edits"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    candidate_id: Mapped[str] = mapped_column(String(64), ForeignKey("candidates.id"), nullable=False, index=True)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    editor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    editor_name: Mapped[str] = mapped_column(String(64), nullable=False)
    editor_emp_no: Mapped[str] = mapped_column(String(32), nullable=False)
    edit_reason: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    edited_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Lead(Base):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    name_token: Mapped[str] = mapped_column(String(128), nullable=False)
    phone_token: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    name_masked: Mapped[str] = mapped_column(String(64), nullable=False)
    phone_masked: Mapped[str] = mapped_column(String(32), nullable=False)
    source_channel: Mapped[str] = mapped_column(String(64), nullable=False, default="channel_import")
    city: Mapped[str] = mapped_column(String(64), nullable=False, default="上海市")
    region: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    area_text: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    target_station_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("stations.id"), nullable=True)
    assigned_recruiter_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    routing_rule_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    routing_strategy: Mapped[str] = mapped_column(String(32), nullable=False, default="round_robin")
    candidate_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("candidates.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="assigned")
    import_batch_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    raw_note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    candidate_id: Mapped[str] = mapped_column(String(64), ForeignKey("candidates.id"), nullable=False, index=True)
    station_id: Mapped[str] = mapped_column(String(64), ForeignKey("stations.id"), nullable=False, index=True)
    slot_start: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    slot_end: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="booked", index=True)  # booked|cancelled|done|no_show
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (Index("ix_bookings_station_slot_status", "station_id", "slot_start", "status"),)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    aggregate_type: Mapped[str] = mapped_column(String(32), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)  # pending|retrying|delivered|dead_letter
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    next_retry_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivered_at: Mapped[datetime.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WebhookSubscription(Base):
    __tablename__ = "webhook_subscriptions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    url: Mapped[str] = mapped_column(String(512), nullable=False)
    secret: Mapped[str] = mapped_column(String(256), nullable=False)
    event_types_json: Mapped[str] = mapped_column(Text, nullable=False, default='["*"]')
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    event_id: Mapped[str] = mapped_column(String(64), ForeignKey("outbox_events.id"), nullable=False, index=True)
    subscription_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("webhook_subscriptions.id"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    signature: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class VaultMockRecord(Base):
    """Contract v1 Task 5 Vault mock table (plaintext stored only inside isolated mock vault table)."""

    __tablename__ = "vault_mock_records"

    token: Mapped[str] = mapped_column(String(128), primary_key=True)
    pii_type: Mapped[str] = mapped_column(String(32), nullable=False)
    value_plain: Mapped[str] = mapped_column(Text, nullable=False)
    masked: Mapped[str] = mapped_column(String(128), nullable=False)
    hmac_digest: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class VaultAuditRecord(Base):
    """Audit trail for Task 5 Vault detokenize invocations (allowed & denied)."""

    __tablename__ = "vault_audit_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    token: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False, default="detokenize")
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_emp_no: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)  # allowed | denied
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MockAgentSession(Base):
    """Contract v1 Task 1 Mock Agent session store."""

    __tablename__ = "mock_agent_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_uuid)
    candidate_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    messages_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    extracted_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
