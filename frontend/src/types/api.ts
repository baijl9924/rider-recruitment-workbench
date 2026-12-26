export type CandidateStatus =
  | 'new'
  | 'collecting'
  | 'complete'
  | 'booked'
  | 'interviewed'
  | 'hired'
  | 'rejected'
  | 'handoff';

export type JobType = 'fulltime' | 'parttime' | 'undecided';
export type HealthCertStatus = 'none' | 'holding' | 'processing' | 'unknown';
export type BookingStatus = 'booked' | 'cancelled' | 'done' | 'no_show';
export type RoutingStrategy = 'by_station' | 'by_region' | 'round_robin';

export interface StaffProfile {
  user_id: string;
  name: string;
  emp_no: string;
  role: string;
  cities: string[];
  stations: string[];
  watermark_text: string;
}

export interface DemoStaffItem {
  user_id: string;
  name: string;
  emp_no: string;
  role: string;
  region: string;
  station_id: string | null;
  watermark_text: string;
}

export interface EligibilityCheck {
  code: string;
  label: string;
  status: 'pass' | 'warn' | 'fail';
  symbol: '✓' | '!';
  detail: string;
}

export interface CandidateFieldEdit {
  id: string;
  candidate_id: string;
  field_name: string;
  old_value: string | null;
  new_value: string | null;
  editor_id: string;
  editor_name: string;
  editor_emp_no: string;
  edit_reason: string;
  edited_at: string;
}

export interface BookingItem {
  id: string;
  candidate_id: string;
  station_id: string;
  slot_start: string;
  slot_end: string;
  status: BookingStatus;
  notes: string;
  created_by: string;
  candidate_name_masked?: string | null;
  candidate_phone_masked?: string | null;
  station_name?: string | null;
  created_at: string;
  updated_at: string;
}

export interface CandidateItem {
  id: string;
  name_token: string;
  phone_token: string;
  birth_ym: string | null;
  area_text: string | null;
  job_type: JobType;
  has_ebike: boolean | null;
  start_text: string | null;
  experience_text: string | null;
  health_cert: HealthCertStatus;
  source_channel: string;
  station_id: string | null;
  status: CandidateStatus;
  consent_version: string | null;
  consent_at: string | null;
  retention_until: string | null;
  created_at: string;
  updated_at: string;
  name_masked: string;
  phone_masked: string;
  city: string;
  station_name: string | null;
  assigned_recruiter_id: string | null;
  assigned_recruiter_name: string | null;
  intent_score: number;
  ai_summary: string;
  dialog_highlights: Array<{ q: string; a: string }>;
  eligibility_checks: EligibilityCheck[];
  allowed_transitions: CandidateStatus[];
  reject_reason: string | null;
  handoff_reason: string | null;
  hired_confirmed_by: string | null;
}

export interface CandidateDetail extends CandidateItem {
  field_edits: CandidateFieldEdit[];
  bookings: BookingItem[];
}

export interface StationItem {
  id: string;
  name: string;
  city: string;
  district: string;
  address: string;
  lat: number;
  lng: number;
  open_quota: number;
  daily_slot_capacity: number;
  slot_hours: string[];
  is_active: boolean;
  active_bookings_count: number;
}

export interface BookableSlot {
  slot_start: string;
  slot_end: string;
  label: string;
  capacity: number;
  booked_count: number;
  remaining: number;
  available: boolean;
}

export interface StationRecommendationItem {
  station: StationItem;
  distance_km: number;
  score: number;
  bookable_slots: BookableSlot[];
}

export interface InterviewSchedule {
  view: 'day' | 'week';
  start_date: string;
  end_date: string;
  station_id: string | null;
  total_bookings: number;
  days: Array<{
    date: string;
    weekday: string;
    bookings: BookingItem[];
  }>;
}

export interface LeadItem {
  id: string;
  name_token: string;
  phone_token: string;
  name_masked: string;
  phone_masked: string;
  source_channel: string;
  city: string;
  region: string;
  area_text: string;
  target_station_id: string | null;
  target_station_name: string | null;
  assigned_recruiter_id: string | null;
  assigned_recruiter_name: string | null;
  routing_strategy: string;
  candidate_id: string | null;
  status: string;
  import_batch_id: string | null;
  raw_note: string;
  created_at: string;
}

export interface LeadImportSummary {
  batch_id: string;
  total_rows: number;
  imported_count: number;
  duplicate_count: number;
  invalid_count: number;
  strategy_breakdown: Record<string, number>;
  recruiter_breakdown: Record<string, number>;
}

export interface RoutingRuleItem {
  id: string;
  name: string;
  strategy: RoutingStrategy;
  priority: number;
  station_id: string | null;
  region: string | null;
  recruiter_ids: string[];
  cursor_index: number;
  is_active: boolean;
}

export interface OutboxEventItem {
  id: string;
  event_type: string;
  aggregate_type: string;
  aggregate_id: string;
  idempotency_key: string;
  payload: Record<string, unknown>;
  status: string;
  attempt_count: number;
  max_attempts: number;
  last_error: string | null;
  delivered_at: string | null;
  created_at: string;
}

export interface VaultAuditItem {
  id: string;
  token: string;
  action: string;
  actor_id: string;
  actor_name: string;
  actor_emp_no: string;
  actor_role: string;
  reason: string;
  outcome: string;
  created_at: string;
}

export interface WorkbenchSummary {
  total_candidates: number;
  by_status: Record<string, number>;
  handoff_pending: number;
  today_bookings: number;
  total_open_quota: number;
  total_leads: number;
  outbox_pending: number;
  outbox_delivered: number;
}
