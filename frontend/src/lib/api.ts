/**
 * RainPool API client. The base URL comes from VITE_API_URL (the Android app
 * points it at the backend's LAN address); in dev it defaults to the Vite
 * proxy at /api. No keys live in the browser.
 */
export const API_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";
export const FARM_ID = "RP001";

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === "string" ? detail : `HTTP ${status}`);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, "network");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body?.detail ?? body);
  return body as T;
}

export const get = <T>(path: string) => request<T>(path);
export const post = <T>(path: string, data?: unknown) =>
  request<T>(path, { method: "POST", body: data === undefined ? undefined : JSON.stringify(data) });

// --- types (subset of what the backend returns) ---------------------------------

export type Level = "green" | "amber" | "red";
export type EventType = "flood" | "drought";
export type VerificationStatus = "verified" | "anomaly" | "insufficient_data";
export type PayoutStatus = "none" | "pending" | "paid" | "rejected";

export interface Reading {
  device_id: string;
  ts: number;
  seq: number;
  rain_mm_interval: number;
  rain_mm_24h: number;
  soil_moisture_pct: number;
  water_level_cm: number;
  temp_c: number;
  humidity_pct: number;
  battery_v: number;
}

export interface Farm {
  id: string;
  name: string;
  crop: string;
  stage: string;
  acres: number;
  region: string;
  policy_id: string | null;
  coverage_inr: number | null;
  latest_reading: Reading | null;
}

export type Evidence = Record<"iot" | "water_level" | "soil" | "weather" | "satellite", number | null>;

export interface Risk {
  flood: number;
  drought: number;
  crop_stress: number;
  level: Level;
  primary: EventType;
  reasons: string[];
  evidence: Record<EventType, Evidence>;
  satellite: { label: string; ndvi: number; ndvi_baseline: number; flooded_fraction: number };
  weather: { source: string; simulated: boolean };
  notice: string;
}

export interface ForecastDay {
  day: number;
  date: string;
  rain_mm: number;
  temp_max_c: number;
  flood: number;
  drought: number;
  overall: number;
  level: Level;
}

export interface Forecast {
  days: ForecastDay[];
  peak: ForecastDay | null;
  weather: { source: string; simulated: boolean };
}

export interface Check {
  name: string;
  status: "pass" | "fail" | "n/a";
  detail: string;
}

export interface Verification {
  online: boolean;
  trust: number | null;
  checks: Check[];
  last_reading_age_sim_s: number | null;
}

export interface RuleCheck {
  rule: string;
  passed: boolean;
  detail: string;
}

export interface Decision {
  eligible: boolean;
  tier: string | null;
  amount_inr: number;
  reasons: string[];
  checks: RuleCheck[];
  final: boolean;
}

export interface Payout {
  event_id: string;
  tier: string;
  amount_inr: number;
  amount_token: string;
  token: string;
  status: "paid" | "simulated";
  simulated: boolean;
  tx_hash: string | null;
  block_number: number | null;
  network: string | null;
  created_at: string;
}

export interface RainEvent {
  event_id: string;
  type: EventType;
  started_at: string;
  ended_at: string | null;
  tier: string | null;
  risk_score: number;
  evidence: Partial<Evidence>;
  confidence: number;
  confidence_reduced: boolean;
  verification_status: VerificationStatus;
  status_text: string;
  manual_review: boolean;
  reasons: string[];
  checks: Check[];
  payout_status: PayoutStatus;
  event_hash: string | null;
  tx_hash: string | null;
}

export interface EventDetail extends RainEvent {
  policy_check: Decision;
  payout: Payout | null;
}

export interface Integrity {
  status: "ok" | "mismatch" | "not_hashed";
  stored_hash: string | null;
  recomputed_hash: string | null;
  onchain_hash: string | null;
  matches_stored: boolean | null;
  matches_onchain: boolean | null;
  detail: string;
}

export interface Policy {
  policy_id: string;
  coverage_inr: number;
  flood: { rain_24h_mm: number; water_level_cm: number; duration_hours: number };
  drought: { dry_days: number; soil_moisture_pct_below: number };
  tiers: Record<"moderate" | "severe" | "extreme", number>;
  tier_rules: { flood?: Record<string, { rain_24h_mm: number }> };
  min_confidence: number;
  active_from: string;
  active_to: string;
}

export interface DemoState {
  name: string;
  speed: number;
  available: Record<string, string>;
}

export interface Health {
  status: string;
  payouts: "onchain" | "simulated";
  notice: string;
}

export const api = {
  health: () => get<Health>("/health"),
  farm: () => get<Farm>(`/farms/${FARM_ID}`),
  readings: (hours = 24) => get<{ readings: Reading[] }>(`/farms/${FARM_ID}/readings?hours=${hours}`),
  risk: () => get<Risk>(`/farms/${FARM_ID}/risk`),
  forecast: () => get<Forecast>(`/farms/${FARM_ID}/forecast-risk`),
  events: () => get<{ events: RainEvent[] }>(`/farms/${FARM_ID}/events`),
  verification: () => get<Verification>(`/farms/${FARM_ID}/verification`),
  event: (id: string) => get<EventDetail>(`/events/${id}`),
  pay: (id: string) => post<{ payout: Payout; decision: Decision }>(`/events/${id}/payout`),
  integrity: (id: string) => get<Integrity>(`/events/${id}/verify-integrity`),
  payouts: () => get<{ payouts: Payout[]; total_inr: number }>(`/payouts?farm_id=${FARM_ID}`),
  policy: () => get<Policy>(`/policies/${FARM_ID}`),
  demo: () => get<DemoState>("/demo/scenario"),
  setScenario: (name: string, speed: number) => post<DemoState>("/demo/scenario", { name, speed }),
  reset: () => post<{ status: string }>("/demo/reset"),
};
