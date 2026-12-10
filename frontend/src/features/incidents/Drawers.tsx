import { useQuery } from '@tanstack/react-query'
import { MapPin } from 'lucide-react'
import type { ReactNode } from 'react'
import { navigate } from '../../app/router'
import { Button, Drawer, ErrorNote, SeverityBadge, Skeleton, Tag } from '../../components/ui'
import { api } from '../../lib/api/client'
import { fmtTime, ruleLabel, titleCase } from '../../lib/format'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { useFrameDetail } from '../mission/hooks'
import { missionKey } from '../mission/replay'

/** One drawer host: opening evidence never mutates replay state. */
export function DrawerHost() {
  const drawer = useUi((s) => s.drawer)
  const close = () => useUi.getState().openDrawer(null)
  return (
    <Drawer
      open={drawer !== null}
      onClose={close}
      title={drawer?.kind === 'alert' ? 'Incident detail' : `Frame ${drawer?.id ?? ''}`}
    >
      {drawer?.kind === 'frame' && <FrameDetailBody fid={drawer.id} />}
      {drawer?.kind === 'alert' && <AlertDetailBody aid={drawer.id} />}
    </Drawer>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[130px_1fr] gap-2 py-1 text-[13px]">
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  )
}

function FrameDetailBody({ fid }: { fid: string }) {
  const { id, tz } = useMissionCtx()
  const q = useFrameDetail(fid)
  if (q.isLoading) return <Skeleton className="h-60" />
  if (q.isError) return <ErrorNote error={q.error} onRetry={() => q.refetch()} />
  const d = q.data
  if (!d) return null
  const t = d.frame.telemetry
  return (
    <div className="space-y-4">
      <img
        src={api.frameImageUrl(id, fid)}
        alt={`Simulated schematic for frame ${fid} (not camera footage)`}
        className="aspect-video w-full rounded border border-line bg-shell object-contain"
      />
      <p className="text-xs text-muted">{d.image_label}. Images visualize scene metadata; detections come from the text description.</p>
      <dl>
        <Row label="Captured">{fmtTime(d.frame.captured_at, tz, true)}</Row>
        <Row label="Status">
          {d.frame.status}
          {d.frame.status_reason && ` (${d.frame.status_reason})`}
        </Row>
        <Row label="Raw description">{d.frame.raw_description || <em className="text-muted">(empty)</em>}</Row>
        <Row label="Telemetry">
          {t ? (
            <span className="font-mono text-xs">
              {fmtTime(t.observed_at, tz)} · alt {t.altitude_m ?? '?'} m · batt {t.battery_percent ?? '?'}% · {t.zone ?? 'zone ?'} ·{' '}
              {t.drone_state}
            </span>
          ) : (
            <span className="text-sev-warn">unknown (missing or stale; never zero)</span>
          )}
        </Row>
      </dl>
      <section>
        <h3 className="mb-1 text-[13px] font-semibold">Extracted observations ({d.observations.length})</h3>
        {d.observations.length === 0 && <p className="text-xs text-muted">None. The frame stays indexed.</p>}
        <ul className="space-y-2">
          {d.observations.map((o) => (
            <li key={o.observation_id} className="rounded border border-line bg-panel-2 p-2 text-xs">
              <div className="flex flex-wrap gap-1">
                <Tag>{o.category}</Tag>
                {Object.entries(o.attributes).map(([k, v]) => (
                  <Tag key={k}>
                    {k}: {v}
                  </Tag>
                ))}
                {o.action && <Tag>action: {o.action}</Tag>}
                <Tag>zone: {o.zone ?? 'unknown'}</Tag>
                {o.track_id && <Tag>track {o.track_id}</Tag>}
                <Tag>{o.extraction_mode}</Tag>
              </div>
              <p className="mt-1 text-muted">“{o.evidence_text}”</p>
              {o.uncertainty && <p className="mt-1 text-sev-warn">Uncertainty: {o.uncertainty}</p>}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

function AlertDetailBody({ aid }: { aid: string }) {
  const { id, tz } = useMissionCtx()
  const q = useQuery({
    queryKey: [...missionKey(id), 'alert', aid],
    queryFn: ({ signal }) => api.alert(id, aid, signal),
  })
  const ui = useUi.getState()
  if (q.isLoading) return <Skeleton className="h-60" />
  if (q.isError) return <ErrorNote error={q.error} onRetry={() => q.refetch()} />
  if (!q.data) return null
  const { alert: a, dispatches } = q.data
  const viewOnMap = () => {
    ui.setFocusZone(a.zone ?? null)
    ui.openDrawer(null)
    navigate('overview')
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={a.severity} />
        <span className="text-base font-semibold">{ruleLabel(a.rule_id)}</span>
        <Tag>{a.status}</Tag>
      </div>
      <dl>
        <Row label="Rule">
          <span className="font-mono text-xs">
            {a.rule_id} · {a.policy_version}
          </span>
        </Row>
        <Row label="Event time">{fmtTime(a.event_time, tz, true)}</Row>
        <Row label="Processed at">
          <span title="Wall-clock time the confirming replay step committed">{new Date(a.processed_at).toLocaleTimeString()}</span>
        </Row>
        <Row label="Zone">{a.zone ? `${titleCase(a.zone)} (approximate zone location)` : 'unknown'}</Row>
        <Row label="Rationale">{a.rationale}</Row>
        <Row label="Recommendation">{a.recommendation}</Row>
        <Row label="Uncertainty">
          A configured risk signal, not proof of wrongdoing. Matching attributes do not establish identity. Verify with
          authorized personnel.
        </Row>
        <Row label="Local sink">
          {a.dispatch_status}
          {dispatches.map((d, i) => (
            <span key={i} className="ml-2 text-xs text-muted">
              [{d.status}
              {d.error ? `: ${d.error}` : ''}]
            </span>
          ))}
        </Row>
      </dl>
      {a.zone && (
        <Button onClick={viewOnMap}>
          <MapPin size={14} aria-hidden /> View on map
        </Button>
      )}
      <section>
        <h3 className="mb-1 text-[13px] font-semibold">Evidence ({a.evidence.length})</h3>
        <ul className="space-y-1">
          {a.evidence.map((e) => (
            <li key={`${e.kind}:${e.ref}`} className="flex items-start gap-2 rounded border border-line bg-panel-2 p-2 text-xs">
              <Tag>{e.kind}</Tag>
              <div className="min-w-0 flex-1">
                <div className="font-mono">
                  {e.ref} · {fmtTime(e.at, tz)}
                </div>
                <div className="text-muted">{e.summary}</div>
              </div>
              {e.kind === 'frame' && (
                <Button variant="ghost" className="text-xs" onClick={() => ui.openDrawer({ kind: 'frame', id: e.ref })}>
                  Open frame
                </Button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
