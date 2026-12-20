import { DEFAULT_REPLAY_INPUT } from '../data/corridor';
import snapshots from '../data/offline-replay.json';
import type {
  ApiSourceMode,
  CreateTripInput,
  SubmitObservationInput,
  TripResponse,
} from '../types';

export const AWS_API_URL =
  import.meta.env.VITE_API_BASE_URL ||
  'https://vs04la5ze9.execute-api.ap-south-1.amazonaws.com';

export const LOCAL_API_URL = 'http://127.0.0.1:8000';

export interface ApiTraceEntry {
  id: string;
  timestamp: string;
  method: string;
  path: string;
  status: number;
  latencyMs: number;
  summary: string;
  ok: boolean;
}

const traceListeners = new Set<(entries: ApiTraceEntry[]) => void>();
let traceLog: ApiTraceEntry[] = [];

function recordTrace(entry: Omit<ApiTraceEntry, 'id' | 'timestamp'>) {
  const full: ApiTraceEntry = {
    ...entry,
    id: `tr_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    timestamp: new Date().toLocaleTimeString('en-GB', { hour12: false }),
  };
  traceLog = [full, ...traceLog].slice(0, 20);
  traceListeners.forEach((cb) => cb(traceLog));
}

export function getApiTraces(): ApiTraceEntry[] {
  return traceLog;
}

export function subscribeApiTraces(cb: (entries: ApiTraceEntry[]) => void): () => void {
  traceListeners.add(cb);
  cb(traceLog);
  return () => {
    traceListeners.delete(cb);
  };
}

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function resolveBaseUrl(source: ApiSourceMode): string {
  if (source === 'local') return LOCAL_API_URL;
  return AWS_API_URL.replace(/\/$/, '');
}

async function requestJson<T>(
  url: string,
  method: string,
  path: string,
  options: RequestInit = {},
  summarize?: (parsed: Record<string, unknown>, status: number) => string,
): Promise<T> {
  const started = performance.now();
  try {
    const res = await fetch(url, { ...options, signal: AbortSignal.timeout(12000) });
    const latencyMs = Math.round(performance.now() - started);
    const text = await res.text();
    const parsed = text ? (JSON.parse(text) as Record<string, unknown>) : {};
    const summary = summarize
      ? summarize(parsed, res.status)
      : res.ok
        ? 'OK'
        : String(parsed.error || `HTTP ${res.status}`);
    recordTrace({ method, path, status: res.status, latencyMs, summary, ok: res.ok });
    if (!res.ok) {
      const code = String(parsed.error || `http_${res.status}`);
      const message = String(parsed.message || `Request failed with HTTP ${res.status}`);
      throw new ApiError(res.status, code, message);
    }
    return parsed as T;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    const latencyMs = Math.round(performance.now() - started);
    recordTrace({
      method,
      path,
      status: 0,
      latencyMs,
      summary: err instanceof Error ? err.message : 'Network error',
      ok: false,
    });
    throw err;
  }
}

// Offline replay uses exported production-engine decisions, not a second approximation.
function applyMockOptions(
  stepIndex: number,
  input?: Partial<Pick<CreateTripInput, 'onward_run_id' | 'transfer_preference' | 'mode'>>,
): TripResponse {
  if (input?.mode === 'manual') throw new ApiError(400, 'offline_replay_only', 'Manual reporting requires the cloud or local API.');
  const key = `${input?.onward_run_id ?? DEFAULT_REPLAY_INPUT.onward_run_id}/${input?.transfer_preference ?? 'standard'}`;
  const variants = snapshots as unknown as Record<string, TripResponse[]>;
  const frames = variants[key];
  if (!frames) throw new ApiError(400, 'unsupported_replay', 'This replay configuration is not available.');
  const trip = structuredClone(frames[Math.max(0, Math.min(stepIndex, frames.length - 1))]);
  if (trip.decision.latest_alert) trip.decision.latest_alert.delivery_state = 'simulated';
  return trip;
}

export async function createTrip(
  source: ApiSourceMode,
  input: CreateTripInput,
): Promise<TripResponse> {
  if (source === 'mock') {
    const trip = applyMockOptions(0, input);
    trip.trip_id = `trip_mock_${crypto.randomUUID()}`;
    return trip;
  }
  const base = resolveBaseUrl(source);
  return requestJson<TripResponse>(
    `${base}/trips`,
    'POST',
    '/trips',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    },
    (p, st) => (st < 300 ? `created ${String(p.trip_id || '')} (${input.mode})` : String(p.error || st)),
  );
}

export async function getTrip(
  source: ApiSourceMode,
  tripId: string,
  token: string,
  mockStep = 0,
  mockOptions?: Partial<Pick<CreateTripInput, 'onward_run_id' | 'transfer_preference' | 'mode'>>,
): Promise<TripResponse> {
  if (source === 'mock') {
    const trip = applyMockOptions(mockStep, mockOptions);
    trip.trip_id = tripId;
    return trip;
  }
  const base = resolveBaseUrl(source);
  const path = `/trips/${tripId}`;
  return requestJson<TripResponse>(
    `${base}/trips/${encodeURIComponent(tripId)}`,
    'GET',
    path,
    {
      method: 'GET',
      headers: { Authorization: `Bearer ${token}` },
    },
    (p, st) => {
      const dec = p.decision as Record<string, unknown> | undefined;
      return st < 300 ? `status=${String(dec?.status || 'ok')}` : String(p.error || st);
    },
  );
}

export async function advanceReplay(
  source: ApiSourceMode,
  tripId: string,
  token: string,
  targetStep?: number,
  mockOptions?: Partial<Pick<CreateTripInput, 'onward_run_id' | 'transfer_preference' | 'mode'>>,
): Promise<TripResponse> {
  if (source === 'mock') {
    const trip = applyMockOptions(targetStep ?? 0, mockOptions);
    trip.trip_id = tripId;
    return trip;
  }
  const base = resolveBaseUrl(source);
  const path = `/trips/${tripId}/replay/advance`;
  return requestJson<TripResponse>(
    `${base}/trips/${encodeURIComponent(tripId)}/replay/advance`,
    'POST',
    path,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(targetStep === undefined ? {} : { target_step: targetStep }),
    },
    (p, st) => {
      const dec = p.decision as Record<string, unknown> | undefined;
      const wdr = dec?.withdrawn_candidate as Record<string, unknown> | undefined;
      const rec = dec?.recommended_candidate as Record<string, unknown> | undefined;
      if (st >= 300) return String(p.error || st);
      return `step=${targetStep ?? '+1'} status=${String(dec?.status)} rec=${String(rec?.service_code || 'none')}${wdr ? ` withdrew=${String(wdr.service_code)}` : ''}`;
    },
  );
}

export async function submitObservation(
  source: ApiSourceMode,
  tripId: string,
  token: string,
  obs: SubmitObservationInput,
): Promise<TripResponse> {
  if (source === 'mock') {
    throw new ApiError(
      400,
      'mock_read_only',
      'Live observation ingestion requires AWS Live or Local API (:8000).',
    );
  }
  const base = resolveBaseUrl(source);
  const path = `/trips/${tripId}/updates`;
  return requestJson<TripResponse>(
    `${base}/trips/${encodeURIComponent(tripId)}/updates`,
    'POST',
    path,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(obs),
    },
    (p, st) => {
      const dec = p.decision as Record<string, unknown> | undefined;
      if (st === 409) return '409 Conflict (monotonic guard)';
      if (st >= 300) return String(p.error || st);
      return `${obs.run_id.split(':')[1]} P${obs.platform ?? '?'} → ${String(dec?.status)}`;
    },
  );
}
