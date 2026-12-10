// Time is the spine: processed frames as ticks, alerts as markers at their event time, and the
// frame being viewed. Only processed data is drawn (no future frames, no hidden labels).
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Info, OctagonAlert, TriangleAlert, CircleAlert } from 'lucide-react'
import { api } from '../../lib/api/client'
import { fmtTime, ruleLabel } from '../../lib/format'
import { useUi } from '../../stores/ui'
import { openAlert } from '../incidents/openAlert'
import { useMissionCtx } from './context'
import { useAlerts, useViewedFrame } from './hooks'
import { missionKey } from './replay'

const MAX = 100 // the API's page limit
const SHAPE = { INFO: Info, MEDIUM: CircleAlert, HIGH: TriangleAlert, CRITICAL: OctagonAlert }
const WORD = { INFO: 'Info', MEDIUM: 'Medium', HIGH: 'High', CRITICAL: 'Critical' }

export function Timeline() {
  const { id, tz } = useMissionCtx()
  const { total, viewIndex } = useViewedFrame()
  const setViewIndex = useUi((s) => s.setViewIndex)
  const offset = Math.max(0, total - MAX)
  const frames = useQuery({
    queryKey: [...missionKey(id), 'frames', 'timeline', offset],
    queryFn: ({ signal }) => api.frames(id, { limit: MAX, offset }, signal),
    enabled: total > 0,
    placeholderData: keepPreviousData,
  })
  const alerts = useAlerts()
  const items = frames.data?.items ?? []
  if (total === 0 || items.length === 0) return null
  const times = items.map((f) => Date.parse(f.captured_at))
  const [lo, hi] = [times[0], times[times.length - 1]]
  const pos = (t: number) => (hi === lo ? 50 : ((t - lo) / (hi - lo)) * 100)
  const cursor = viewIndex === null ? items.length - 1 : viewIndex - offset
  const nearest = (x: number) => {
    const t = lo + x * (hi - lo)
    let best = 0
    times.forEach((v, i) => Math.abs(v - t) < Math.abs(times[best] - t) && (best = i))
    return best
  }
  const markers = (alerts.data?.items ?? []).filter((a) => {
    const t = Date.parse(a.event_time)
    return t >= lo && t <= hi
  })
  return (
    <section aria-label="Patrol timeline" className="border border-line bg-panel px-3 pt-2 pb-1">
      <div className="relative h-14">
        {/* Pointer shortcut only; the replay slider above is the keyboard path to every frame. */}
        <div
          aria-hidden
          className="absolute inset-x-0 top-7 h-6 cursor-pointer"
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect()
            const i = nearest((e.clientX - r.left) / r.width)
            setViewIndex(offset + i >= total - 1 ? null : offset + i)
          }}
        >
          <div className="absolute top-1/2 h-px w-full bg-edge" />
          {times.map((t, i) => (
            <span key={i} className="absolute top-1.5 h-3 w-px bg-muted" style={{ left: `${pos(t)}%` }} />
          ))}
          {cursor >= 0 && cursor < times.length && (
            <span className="absolute top-0 h-6 w-0.5 -translate-x-1/2 bg-primary" style={{ left: `${pos(times[cursor])}%` }} />
          )}
        </div>
        {markers.map((a) => {
          const Icon = SHAPE[a.severity]
          return (
            <button
              key={a.alert_id}
              type="button"
              onClick={() => openAlert(a.alert_id, true)}
              aria-label={`${WORD[a.severity]}: ${ruleLabel(a.rule_id)} at ${fmtTime(a.event_time, tz)}`}
              title={`${ruleLabel(a.rule_id)}, ${fmtTime(a.event_time, tz)}`}
              className={`absolute top-0 -translate-x-1/2 p-0.5 ${a.severity === 'MEDIUM' ? 'text-sev-warn' : a.severity === 'INFO' ? 'text-sev-info' : 'text-sev-high'}`}
              style={{ left: `${pos(Date.parse(a.event_time))}%` }}
            >
              <Icon size={18} aria-hidden />
            </button>
          )
        })}
      </div>
      <div className="flex justify-between text-xs tabular-nums text-muted">
        <span>{fmtTime(items[0].captured_at, tz)}</span>
        {offset > 0 && <span>Showing the latest {items.length} of {total} frames</span>}
        <span>{fmtTime(items[items.length - 1].captured_at, tz)}</span>
      </div>
    </section>
  )
}
