// Test helpers: a URL-routed fetch stub and typed fixtures. Tests never reach a real API or LLM.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactNode } from 'react'
import { vi } from 'vitest'
import type { Alert, AnalystResponse, MissionSnapshot, SpatialResponse } from '../lib/api/client'
import { MissionContext } from '../features/mission/context'

type Handler = (url: URL, init?: RequestInit) => unknown | Promise<unknown>
export type Routes = [method: string, pattern: RegExp, handler: Handler][]

export class HttpError {
  status: number
  body: unknown
  constructor(status: number, body: unknown) {
    this.status = status
    this.body = body
  }
}

export function stubFetch(routes: Routes) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost')
    const method = init?.method ?? 'GET'
    if (init?.signal?.aborted) throw new DOMException('aborted', 'AbortError')
    const r = routes.find(([m, p]) => m === method && p.test(url.pathname))
    if (!r) return new Response(JSON.stringify({ error: { code: 'not_found', message: 'nf', request_id: 'x' } }), { status: 404 })
    try {
      return new Response(JSON.stringify(await r[2](url, init)), { status: 200 })
    } catch (e) {
      if (e instanceof HttpError) return new Response(JSON.stringify(e.body), { status: e.status })
      throw e
    }
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

export function snapshot(over: { id?: string; revision?: number; done?: boolean; latest?: string | null } = {}): MissionSnapshot {
  const id = over.id ?? 'M1'
  return {
    mission: {
      mission_id: id, scenario_id: 'D3', property_id: 'p', property_version: 1, display_timezone: 'Asia/Kolkata',
      started_at: '2026-12-06T23:50:00+05:30', ended_at: null, simulated: true, policy_version: 'policy-v1',
      revision: over.revision ?? 0, cursor: 0,
    },
    counters: {
      frames_accepted: 0, frames_late: 0, frames_duplicate_ignored: 0, frames_rejected: 0, telemetry_accepted: 0,
      telemetry_duplicate_ignored: 0, telemetry_rejected: 0, processed_watermark: null, telemetry_watermark: null,
    },
    latest_telemetry: null, latest_frame_id: over.latest ?? null, deliveries_consumed: 0, deliveries_total: 10,
    frames_total: 5, done: over.done ?? false, events_total: 0, alerts_total: 0, alerts_open: 0,
  } as MissionSnapshot
}

export const alert = (over: Partial<Alert> = {}): Alert =>
  ({
    alert_id: 'AL-1', mission_id: 'M1', rule_id: 'night_loitering', policy_version: 'policy-v1', severity: 'HIGH',
    incident_key: 'k', zone: 'main_gate', event_time: '2026-12-07T00:02:40+05:30', processed_at: '2026-12-09T10:00:00Z',
    status: 'open', rationale: 'Same person at main_gate for 100 s (threshold 90 s).', recommendation: 'Review evidence.',
    evidence: [{ kind: 'frame', ref: 'D3-1207-000100', at: '2026-12-07T00:01:00+05:30', summary: 'A person at the gate' }],
    dispatch_status: 'delivered', ...over,
  }) as Alert

export const answer = (over: Partial<AnalystResponse> = {}): AnalystResponse =>
  ({
    request_id: 'r1', question: 'q', answer: '2 observed entry episodes.', mode: 'deterministic', provider: null,
    fallback_reason: 'llm_disabled', retry_after_s: null,
    evidence: [{ kind: 'frame', id: 'D2-1206-115900', at: '11:59:00', summary: 'entry' }],
    citations_removed: [], truncated: false, rounds: 0, tool_calls: 2, input_tokens: null, output_tokens: null,
    latency_ms: 12, mission_revision: 3, ...over,
  }) as AnalystResponse

export const spatial = (): SpatialResponse =>
  ({
    scene: {
      property_id: 'p', version: 1, synthetic: true, anchor: { lon: -20, lat: -30, ground_ellipsoid_h_m: 50 },
      buildings: [], dock_enu: [5, 5],
      zones: [{ zone_id: 'main_gate', name: 'Main gate', restricted: false, polygon_enu: [[0, 0], [10, 0], [10, 10], [0, 10]] }],
    },
    snapshot: {
      mission_id: 'M1', revision: 1, processed_watermark: null, inspection_time: null, trail: [],
      incident_refs: [{ alert_id: 'AL-1', rule_id: 'night_loitering', severity: 'HIGH', zone: 'main_gate' }],
    },
  }) as unknown as SpatialResponse

export function renderWithMission(ui: ReactNode, snap = snapshot()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  qc.setQueryData(['mission', snap.mission.mission_id], snap)
  const utils = render(
    <QueryClientProvider client={qc}>
      <MissionContext.Provider value={{ id: snap.mission.mission_id, snap, tz: 'Asia/Kolkata' }}>{ui}</MissionContext.Provider>
    </QueryClientProvider>,
  )
  return { qc, ...utils }
}
