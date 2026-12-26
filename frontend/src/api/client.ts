import type {
  BookingItem,
  CandidateDetail,
  CandidateItem,
  DemoStaffItem,
  InterviewSchedule,
  LeadImportSummary,
  LeadItem,
  OutboxEventItem,
  RoutingRuleItem,
  StaffProfile,
  StationItem,
  StationRecommendationItem,
  VaultAuditItem,
  WorkbenchSummary,
} from '../types/api';

const API_BASE = '/api/v1';

let authToken = '';

export function setAuthToken(token: string) {
  authToken = token;
}

export function getAuthToken(): string {
  return authToken;
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (authToken) {
    headers.set('Authorization', `Bearer ${authToken}`);
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json');
  }
  const resp = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: 'no-store',
  });
  if (resp.status === 204) {
    return undefined as T;
  }
  const data = await resp.json().catch(() => ({ code: 'UNKNOWN', message: resp.statusText }));
  if (!resp.ok) {
    throw new ApiError(resp.status, data.code || `HTTP_${resp.status}`, data.message || resp.statusText);
  }
  return data as T;
}

export const api = {
  getDemoStaff: () => request<DemoStaffItem[]>('/auth/demo-staff'),

  issueStaffToken: (user_id: string, role: string) =>
    request<{ access_token: string; expires_in: number; staff: StaffProfile }>('/auth/staff/token', {
      method: 'POST',
      body: JSON.stringify({ user_id, role }),
    }),

  getMe: () => request<StaffProfile>('/auth/me'),

  getRecruiters: () =>
    request<Array<{ id: string; name: string; emp_no: string; role: string; region: string; station_id: string | null; assigned_count: number }>>(
      '/staff/recruiters',
    ),

  getSummary: () => request<WorkbenchSummary>('/workbench/summary'),

  listCandidates: (params: Record<string, string | number | undefined>) => {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== '') sp.set(k, String(v));
    });
    return request<{ items: CandidateItem[]; total: number; page: number; page_size: number }>(
      `/candidates?${sp.toString()}`,
    );
  },

  getCandidateDetail: (id: string) => request<CandidateDetail>(`/candidates/${id}`),

  updateCandidate: (id: string, body: Record<string, unknown>) =>
    request<CandidateDetail>(`/candidates/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  transitionCandidate: (
    id: string,
    body: { target_status: string; reason?: string; human_confirmed?: boolean },
  ) =>
    request<CandidateItem>(`/candidates/${id}/transition`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // Strictly one-time plaintext phone reveal via Task 5 Vault detokenize (never cached)
  revealCandidatePhone: (id: string, reason: string) =>
    request<{
      candidate_id: string;
      phone_token: string;
      phone_plain: string;
      phone_masked: string;
      audit_id: string;
      one_time_only: boolean;
    }>(`/candidates/${id}/reveal-phone`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  listStations: () => request<StationItem[]>('/stations'),

  updateStationQuota: (id: string, body: { open_quota?: number; daily_slot_capacity?: number; is_active?: boolean }) =>
    request<StationItem>(`/stations/${id}/quota`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  recommendStations: (lat: number, lng: number, date?: string) => {
    const sp = new URLSearchParams({ lat: String(lat), lng: String(lng) });
    if (date) sp.set('date', date);
    return request<{ origin_lat: number; origin_lng: number; target_date: string; items: StationRecommendationItem[] }>(
      `/stations/recommend?${sp.toString()}`,
    );
  },

  createBooking: (body: { candidate_id: string; station_id: string; slot_start: string; notes?: string }) =>
    request<BookingItem>('/bookings', {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  rescheduleBooking: (id: string, body: { station_id?: string; slot_start: string; notes?: string }) =>
    request<BookingItem>(`/bookings/${id}/reschedule`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),

  cancelBooking: (id: string, reason: string) =>
    request<BookingItem>(`/bookings/${id}/cancel`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  completeBooking: (id: string, outcome: 'done' | 'no_show', notes = '') =>
    request<BookingItem>(`/bookings/${id}/complete`, {
      method: 'POST',
      body: JSON.stringify({ outcome, notes }),
    }),

  getSchedule: (view: 'day' | 'week', date: string, station_id?: string) => {
    const sp = new URLSearchParams({ view, date });
    if (station_id) sp.set('station_id', station_id);
    return request<InterviewSchedule>(`/schedules?${sp.toString()}`);
  },

  listLeads: () => request<{ items: LeadItem[]; total: number }>('/leads?limit=200'),

  importLeadsFile: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('auto_create_candidate', 'true');
    return request<LeadImportSummary>('/leads/import', {
      method: 'POST',
      body: fd,
    });
  },

  importDemoLeads: () =>
    request<LeadImportSummary>('/leads/import-demo', {
      method: 'POST',
    }),

  listRoutingRules: () => request<RoutingRuleItem[]>('/routing-rules'),

  toggleRoutingRule: (id: string, is_active: boolean) =>
    request<RoutingRuleItem>(`/routing-rules/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ is_active }),
    }),

  listOutboxEvents: () => request<OutboxEventItem[]>('/webhooks/outbox?limit=100'),

  dispatchOutbox: () =>
    request<{ processed_events: number; delivered_count: number; retried_count: number; dead_letter_count: number }>(
      '/webhooks/dispatch?force_retry=true',
      { method: 'POST' },
    ),

  listVaultAudits: () => request<VaultAuditItem[]>('/vault/audit?limit=100'),
};
