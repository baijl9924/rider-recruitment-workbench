"""Pydantic v2 request/response schemas aligned with Shared Interface Contract v1."""

from __future__ import annotations

import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

# --- Shared Contract v1 Enums ---
JobType = Literal["fulltime", "parttime", "undecided"]
HealthCertStatus = Literal["none", "holding", "processing", "unknown"]
CandidateStatus = Literal[
    "new",
    "collecting",
    "complete",
    "booked",
    "interviewed",
    "hired",
    "rejected",
    "handoff",
]
BookingStatus = Literal["booked", "cancelled", "done", "no_show"]
OutboxEventType = Literal[
    "candidate.created",
    "candidate.updated",
    "candidate.completed",
    "booking.created",
    "booking.cancelled",
    "handoff.requested",
]
RoutingStrategy = Literal["by_station", "by_region", "round_robin"]
AgentActionType = Literal["show_stations", "booking_confirmed", "handoff", "end_minor"]


# --- Unified Error Response ---
class ErrorResponse(BaseModel):
    code: str
    message: str


# --- Auth ---
class StaffTokenIssueRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=64)
    role: Literal["recruiter", "station_manager", "ops", "admin", "auditor"] = "recruiter"
    name: str | None = Field(default=None, max_length=64)
    emp_no: str | None = Field(default=None, max_length=32)
    cities: list[str] | None = None
    stations: list[str] | None = None


class StaffProfileResponse(BaseModel):
    user_id: str
    name: str
    emp_no: str
    role: str
    cities: list[str]
    stations: list[str]
    watermark_text: str


class StaffTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    staff: StaffProfileResponse


class CandidateSessionRequest(BaseModel):
    candidate_id: str = Field(..., min_length=1, max_length=64)


class CandidateSessionResponse(BaseModel):
    session_id: str
    session_token: str
    candidate_id: str
    expires_in: int


# --- Contract v1 Vault (Task 5 Mock & HTTP Adapter) ---
class VaultTokenizeRequest(BaseModel):
    type: Literal["name", "phone", "id_card", "bank_card", "address", "other"]
    value: str = Field(..., min_length=1, max_length=512)


class VaultTokenizeResponse(BaseModel):
    token: str
    type: str
    masked: str


class VaultDetokenizeRequest(BaseModel):
    token: str = Field(..., min_length=4, max_length=128)
    reason: str = Field(default="", max_length=500)


class VaultDetokenizeResponse(BaseModel):
    token: str
    type: str
    value: str
    masked: str
    audit_id: str


class VaultMaskResponse(BaseModel):
    token: str
    type: str
    masked: str


class VaultAuditItem(BaseModel):
    id: str
    token: str
    action: str
    actor_id: str
    actor_name: str
    actor_emp_no: str
    actor_role: str
    reason: str
    outcome: str
    created_at: datetime.datetime


# --- Contract v1 Agent (Task 1 Mock) ---
class AgentSessionCreateRequest(BaseModel):
    candidate_id: str | None = None
    source_channel: str = "qr_scan"


class AgentSessionCreateResponse(BaseModel):
    session_id: str


class AgentMessageRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class AgentProgress(BaseModel):
    done: int
    total: int
    fields: list[str]


class AgentMessageResponse(BaseModel):
    reply: str
    quick_replies: list[str]
    progress: AgentProgress
    actions: list[AgentActionType]


# --- Eligibility & Field Edit Audit ---
class EligibilityCheckItem(BaseModel):
    code: str
    label: str
    status: Literal["pass", "warn", "fail"]
    symbol: Literal["✓", "!"]
    detail: str


class CandidateFieldEditItem(BaseModel):
    id: str
    candidate_id: str
    field_name: str
    old_value: str | None
    new_value: str | None
    editor_id: str
    editor_name: str
    editor_emp_no: str
    edit_reason: str
    edited_at: datetime.datetime


# --- Candidate ---
class CandidateCreateRequest(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    name: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=32)
    name_token: str | None = Field(default=None, max_length=128)
    phone_token: str | None = Field(default=None, max_length=128)
    birth_ym: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    area_text: str | None = Field(default=None, max_length=128)
    job_type: JobType = "undecided"
    has_ebike: bool | None = None
    start_text: str | None = Field(default=None, max_length=128)
    experience_text: str | None = Field(default=None, max_length=256)
    health_cert: HealthCertStatus = "unknown"
    source_channel: str = Field(default="qr_scan", max_length=64)
    city: str = Field(default="上海市", max_length=64)
    station_id: str | None = Field(default=None, max_length=64)
    status: CandidateStatus = "new"
    consent_version: str | None = Field(default="v1.0", max_length=32)
    consent_at: datetime.datetime | None = None
    retention_until: datetime.datetime | None = None
    assigned_recruiter_id: str | None = None
    ai_summary: str = ""
    dialog_highlights: list[dict[str, str]] = Field(default_factory=list)


class CandidateUpdateRequest(BaseModel):
    birth_ym: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    area_text: str | None = Field(default=None, max_length=128)
    job_type: JobType | None = None
    has_ebike: bool | None = None
    start_text: str | None = Field(default=None, max_length=128)
    experience_text: str | None = Field(default=None, max_length=256)
    health_cert: HealthCertStatus | None = None
    station_id: str | None = Field(default=None, max_length=64)
    assigned_recruiter_id: str | None = None
    ai_summary: str | None = None
    edit_reason: str = Field(default="招聘专员核实修正", max_length=256)


class CandidateTransitionRequest(BaseModel):
    target_status: CandidateStatus
    reason: str | None = Field(default=None, max_length=500)
    human_confirmed: bool = False


class RevealPhoneRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)
    approval_id: str | None = Field(default=None, max_length=128)


class RevealPhoneResponse(BaseModel):
    candidate_id: str
    phone_token: str
    phone_plain: str
    phone_masked: str
    audit_id: str
    one_time_only: bool = True
    cache_control: str = "no-store"


class CandidateResponse(BaseModel):
    # Contract v1 canonical fields
    id: str
    name_token: str
    phone_token: str
    birth_ym: str | None
    area_text: str | None
    job_type: JobType
    has_ebike: bool | None
    start_text: str | None
    experience_text: str | None
    health_cert: HealthCertStatus
    source_channel: str
    station_id: str | None
    status: CandidateStatus
    consent_version: str | None
    consent_at: datetime.datetime | None
    retention_until: datetime.datetime | None
    created_at: datetime.datetime
    updated_at: datetime.datetime

    # Workbench fields (masked PII ONLY — plaintext phone is NEVER included)
    name_masked: str
    phone_masked: str
    city: str
    station_name: str | None = None
    assigned_recruiter_id: str | None = None
    assigned_recruiter_name: str | None = None
    intent_score: int
    ai_summary: str
    dialog_highlights: list[dict[str, str]] = Field(default_factory=list)
    eligibility_checks: list[EligibilityCheckItem] = Field(default_factory=list)
    allowed_transitions: list[CandidateStatus] = Field(default_factory=list)
    reject_reason: str | None = None
    handoff_reason: str | None = None
    hired_confirmed_by: str | None = None


class CandidateListResponse(BaseModel):
    items: list[CandidateResponse]
    total: int
    page: int
    page_size: int


class CandidateDetailResponse(CandidateResponse):
    field_edits: list[CandidateFieldEditItem] = Field(default_factory=list)
    bookings: list["BookingResponse"] = Field(default_factory=list)


# --- Station & Recommendation ---
class StationCreateRequest(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    city: str = Field(default="上海市", max_length=64)
    district: str = Field(default="浦东新区", max_length=64)
    address: str = Field(default="", max_length=256)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    open_quota: int = Field(default=10, ge=0, le=10000)
    daily_slot_capacity: int = Field(default=10, ge=1, le=500)
    slot_hours: list[str] = Field(default_factory=lambda: ["09:30", "11:00", "14:00", "15:30", "17:00"])


class StationQuotaUpdateRequest(BaseModel):
    open_quota: int | None = Field(default=None, ge=0, le=10000)
    daily_slot_capacity: int | None = Field(default=None, ge=1, le=500)
    slot_hours: list[str] | None = None
    is_active: bool | None = None


class StationResponse(BaseModel):
    id: str
    name: str
    city: str
    district: str
    address: str
    lat: float
    lng: float
    open_quota: int
    daily_slot_capacity: int
    slot_hours: list[str]
    is_active: bool
    active_bookings_count: int = 0
    created_at: datetime.datetime
    updated_at: datetime.datetime


class BookableSlotItem(BaseModel):
    slot_start: datetime.datetime
    slot_end: datetime.datetime
    label: str
    capacity: int
    booked_count: int
    remaining: int
    available: bool


class StationRecommendationItem(BaseModel):
    station: StationResponse
    distance_km: float
    score: float
    bookable_slots: list[BookableSlotItem]


class StationRecommendationResponse(BaseModel):
    origin_lat: float
    origin_lng: float
    target_date: str
    items: list[StationRecommendationItem]


# --- Booking & Schedule ---
class BookingCreateRequest(BaseModel):
    candidate_id: str = Field(..., min_length=1, max_length=64)
    station_id: str = Field(..., min_length=1, max_length=64)
    slot_start: datetime.datetime
    duration_minutes: int = Field(default=30, ge=15, le=180)
    notes: str = Field(default="", max_length=500)


class BookingRescheduleRequest(BaseModel):
    station_id: str | None = Field(default=None, max_length=64)
    slot_start: datetime.datetime
    duration_minutes: int = Field(default=30, ge=15, le=180)
    notes: str | None = Field(default=None, max_length=500)


class BookingCancelRequest(BaseModel):
    reason: str = Field(default="候选人改期/取消", max_length=500)


class BookingCompleteRequest(BaseModel):
    outcome: Literal["done", "no_show"] = "done"
    notes: str = Field(default="", max_length=500)


class BookingResponse(BaseModel):
    id: str
    candidate_id: str
    station_id: str
    slot_start: datetime.datetime
    slot_end: datetime.datetime
    status: BookingStatus
    notes: str
    created_by: str
    candidate_name_masked: str | None = None
    candidate_phone_masked: str | None = None
    station_name: str | None = None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class ScheduleDayGroup(BaseModel):
    date: str
    weekday: str
    bookings: list[BookingResponse]


class InterviewScheduleResponse(BaseModel):
    view: Literal["day", "week"]
    start_date: str
    end_date: str
    station_id: str | None
    total_bookings: int
    days: list[ScheduleDayGroup]


# --- Lead Pool & Routing ---
class RoutingRuleCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    strategy: RoutingStrategy
    priority: int = Field(default=100, ge=1, le=1000)
    station_id: str | None = None
    region: str | None = None
    recruiter_ids: list[str] = Field(..., min_length=1)
    is_active: bool = True


class RoutingRuleUpdateRequest(BaseModel):
    name: str | None = None
    priority: int | None = Field(default=None, ge=1, le=1000)
    station_id: str | None = None
    region: str | None = None
    recruiter_ids: list[str] | None = None
    is_active: bool | None = None


class RoutingRuleResponse(BaseModel):
    id: str
    name: str
    strategy: RoutingStrategy
    priority: int
    station_id: str | None
    region: str | None
    recruiter_ids: list[str]
    cursor_index: int
    is_active: bool
    created_at: datetime.datetime


class LeadCreateItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    phone: str = Field(..., min_length=6, max_length=32)
    source_channel: str = Field(default="channel_import", max_length=64)
    city: str = Field(default="上海市", max_length=64)
    region: str = Field(default="", max_length=64)
    area_text: str = Field(default="", max_length=128)
    target_station_id: str | None = None
    birth_ym: str | None = None
    job_type: JobType = "undecided"
    has_ebike: bool | None = None
    health_cert: HealthCertStatus = "unknown"
    start_text: str | None = None
    experience_text: str | None = None
    note: str = ""


class LeadBatchImportRequest(BaseModel):
    leads: list[LeadCreateItem] = Field(..., min_length=1, max_length=5000)
    auto_create_candidate: bool = True


class LeadResponse(BaseModel):
    id: str
    name_token: str
    phone_token: str
    name_masked: str
    phone_masked: str
    source_channel: str
    city: str
    region: str
    area_text: str
    target_station_id: str | None
    target_station_name: str | None = None
    assigned_recruiter_id: str | None
    assigned_recruiter_name: str | None = None
    routing_rule_id: str | None
    routing_strategy: str
    candidate_id: str | None
    status: str
    import_batch_id: str | None
    raw_note: str
    created_at: datetime.datetime


class LeadImportSummaryResponse(BaseModel):
    batch_id: str
    total_rows: int
    imported_count: int
    duplicate_count: int
    invalid_count: int
    strategy_breakdown: dict[str, int]
    recruiter_breakdown: dict[str, int]
    duplicate_phone_tokens: list[str]


class LeadListResponse(BaseModel):
    items: list[LeadResponse]
    total: int


# --- Outbox & Webhooks ---
class WebhookSubscriptionCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    url: str = Field(..., min_length=8, max_length=512)
    secret: str | None = Field(default=None, min_length=8, max_length=256)
    event_types: list[str] = Field(default_factory=lambda: ["*"])
    is_active: bool = True


class WebhookSubscriptionResponse(BaseModel):
    id: str
    name: str
    url: str
    event_types: list[str]
    is_active: bool
    created_at: datetime.datetime


class OutboxEventResponse(BaseModel):
    id: str
    event_type: str
    aggregate_type: str
    aggregate_id: str
    idempotency_key: str
    payload: dict[str, Any]
    status: str
    attempt_count: int
    max_attempts: int
    next_retry_at: datetime.datetime | None
    last_error: str | None
    delivered_at: datetime.datetime | None
    created_at: datetime.datetime


class WebhookDispatchResultResponse(BaseModel):
    processed_events: int
    delivered_count: int
    retried_count: int
    dead_letter_count: int
    skipped_count: int


# --- Dashboard Summary ---
class WorkbenchSummaryResponse(BaseModel):
    total_candidates: int
    by_status: dict[str, int]
    handoff_pending: int
    today_bookings: int
    total_open_quota: int
    total_leads: int
    outbox_pending: int
    outbox_delivered: int


# --- Contract v1 Cross-Service Station/Slot/Handoff DTOs ---
class ContractStationDTO(BaseModel):
    id: str
    name: str
    city_id: str
    district: str
    address: str
    lat: float
    lng: float
    open_quota: int
    distance_km: float | None = None


class ContractSlotDTO(BaseModel):
    station_id: str
    slot_start: str
    remaining_seats: int


class HandoffCreateRequest(BaseModel):
    session_id: str = Field(default="", max_length=64)
    candidate_id: str = Field(..., min_length=1, max_length=64)
    city_id: str = Field(default="beijing", max_length=64)
    reason: str = Field(default="user_requested", max_length=256)
    summary: str = Field(default="", max_length=1000)


class HandoffDTO(BaseModel):
    id: str
    session_id: str
    candidate_id: str
    city_id: str
    reason: str
    summary: str
    status: str = "open"
    created_at: datetime.datetime


CandidateDetailResponse.model_rebuild()
