import type { ReactNode } from 'react'
import { Drawer, ErrorNote, Skeleton, Tag } from '../../components/ui'
import { api } from '../../lib/api/client'
import { fmtTime, titleCase } from '../../lib/format'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { useFrameDetail } from '../mission/hooks'
import { AlertDetailBody } from './AlertDetail'

/** One drawer host: opening evidence never mutates replay state. */
export function DrawerHost() {
  const drawer = useUi((s) => s.drawer)
  const close = () => useUi.getState().openDrawer(null)
  return (
    <Drawer
      open={drawer !== null}
      onClose={close}
      title={drawer?.kind === 'alert' ? 'Alert' : `Frame ${drawer?.id ?? ''}`}
    >
      {drawer?.kind === 'frame' && <FrameDetailBody fid={drawer.id} />}
      {drawer?.kind === 'alert' && <AlertDetailBody aid={drawer.id} />}
    </Drawer>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[110px_1fr] gap-2 py-1 text-sm">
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
        className="aspect-video w-full border border-line bg-shell object-contain"
      />
      <p className="text-xs text-muted">Simulated drawing, not camera footage. What the system recognises comes from the text description below.</p>
      <dl>
        <Row label="Captured">{fmtTime(d.frame.captured_at, tz, true)}</Row>
        <Row label="Status">
          {d.frame.status}
          {d.frame.status_reason && ` (${d.frame.status_reason})`}
        </Row>
        <Row label="Description">{d.frame.raw_description || <em className="text-muted">(empty)</em>}</Row>
        <Row label="Telemetry">
          {t ? (
            <span className="tabular-nums">
              {fmtTime(t.observed_at, tz)}: {t.drone_state}, over {t.zone ? titleCase(t.zone) : 'an unknown zone'}, altitude{' '}
              {t.altitude_m ?? 'unknown'} m, battery {t.battery_percent ?? 'unknown'}%
            </span>
          ) : (
            <span className="text-sev-warn">Unknown: telemetry was missing or stale for this frame (never shown as zero).</span>
          )}
        </Row>
      </dl>
      <section>
        <h3 className="mb-1 text-sm font-semibold">What the description mentions ({d.observations.length})</h3>
        {d.observations.length === 0 && <p className="text-xs text-muted">Nothing recognised. The frame stays searchable.</p>}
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
                <Tag>{o.extraction_mode === 'llm' ? 'read by AI' : 'read by rules'}</Tag>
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
