// Single typed fetch client. Relative URLs only: same origin in prod, Vite proxy in dev.
// DTO types are generated from FastAPI's OpenAPI schema (schema.d.ts; drift-checked in check.sh).
import { uuid } from '../uuid'
import type { components } from './schema'

type S = components['schemas']
export type Health = S['Health']
export type Scenario = S['ScenarioSummary']
export type MissionSnapshot = S['MissionSnapshot']
export type ReplayResponse = S['ReplayResponse']
export type Frame = S['Frame']
export type FramePage = S['FramePage']
export type FrameDetail = S['FrameDetail']
export type Observation = S['Observation']
export type MissionEvent = S['Event']
export type EventPage = S['EventPage']
export type Alert = S['Alert']
export type AlertPage = S['AlertPage']
export type AlertDetail = S['AlertDetail']
export type SpatialResponse = S['SpatialResponse']
export type PropertyScene = S['PropertyScene']
export type Telemetry = S['Telemetry']
export type AnalystResponse = S['AnalystResponse']
export type SummaryResponse = S['SummaryResponse']
export type EvidenceRef = S['EvidenceRef']
export type Severity = S['Severity']

export interface ApiErrorBody {
  error: { code: string; message: string; request_id: string }
  snapshot?: MissionSnapshot
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null
  readonly snapshot: MissionSnapshot | undefined

  constructor(status: number, body: ApiErrorBody | null, statusText: string, requestId: string | null) {
    super(body?.error.message ?? statusText)
    this.status = status
    this.code = body?.error.code ?? 'http_error'
    this.requestId = body?.error.request_id ?? requestId
    this.snapshot = body?.snapshot
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...init,
    credentials: 'same-origin',
    headers: { Accept: 'application/json', ...(init.body ? { 'Content-Type': 'application/json' } : {}) },
  })
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as ApiErrorBody | null
    throw new ApiError(res.status, body, res.statusText, res.headers.get('X-Request-ID'))
  }
  return (await res.json()) as T
}

export const apiGet = <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal })
export const apiPost = <T>(path: string, body: unknown, signal?: AbortSignal) =>
  request<T>(path, { method: 'POST', body: JSON.stringify(body), signal })

/** Query string from defined, non-empty values only. */
export function qs(params: Record<string, string | number | null | undefined>): string {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const newRequestId = () => uuid().replaceAll('-', '')

const m = (id: string) => `/api/v1/missions/${encodeURIComponent(id)}`

export const api = {
  health: (signal?: AbortSignal) => apiGet<Health>('/api/health', signal),
  scenarios: (signal?: AbortSignal) => apiGet<{ scenarios: Scenario[] }>('/api/v1/scenarios', signal),
  createMission: (scenario_id: string) => apiPost<MissionSnapshot>('/api/v1/missions', { scenario_id }),
  mission: (id: string, signal?: AbortSignal) => apiGet<MissionSnapshot>(m(id), signal),
  step: (id: string, expected_revision: number, frames: number, signal?: AbortSignal) =>
    apiPost<ReplayResponse>(`${m(id)}/replay/step`, { request_id: newRequestId(), expected_revision, frames }, signal),
  reset: (id: string, expected_revision: number) =>
    apiPost<ReplayResponse>(`${m(id)}/replay/reset`, { request_id: newRequestId(), expected_revision }),
  frames: (id: string, q: FrameQuery, signal?: AbortSignal) => apiGet<FramePage>(`${m(id)}/frames${qs({ ...q })}`, signal),
  frame: (id: string, fid: string, signal?: AbortSignal) =>
    apiGet<FrameDetail>(`${m(id)}/frames/${encodeURIComponent(fid)}`, signal),
  frameImageUrl: (id: string, fid: string) => `${m(id)}/frames/${encodeURIComponent(fid)}/image`,
  events: (id: string, q: { limit?: number; offset?: number }, signal?: AbortSignal) =>
    apiGet<EventPage>(`${m(id)}/events${qs(q)}`, signal),
  alerts: (id: string, q: AlertQuery, signal?: AbortSignal) => apiGet<AlertPage>(`${m(id)}/alerts${qs({ ...q })}`, signal),
  alert: (id: string, aid: string, signal?: AbortSignal) =>
    apiGet<AlertDetail>(`${m(id)}/alerts/${encodeURIComponent(aid)}`, signal),
  spatial: (id: string, at: string | null, signal?: AbortSignal) =>
    apiGet<SpatialResponse>(`${m(id)}/spatial${qs({ at })}`, signal),
  summary: (id: string, signal?: AbortSignal) => apiGet<SummaryResponse>(`${m(id)}/summary`, signal),
  ask: (id: string, question: string, signal?: AbortSignal) =>
    apiPost<AnalystResponse>(`${m(id)}/analyst/query`, { question, request_id: newRequestId() }, signal),
}

export interface FrameQuery {
  start?: string
  end?: string
  object_type?: string
  zone?: string
  keyword?: string
  status?: string
  limit?: number
  offset?: number
}

export interface AlertQuery {
  severity?: string
  rule_id?: string
  zone?: string
  status?: string
  limit?: number
  offset?: number
}
