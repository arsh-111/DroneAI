import { useQueryClient } from '@tanstack/react-query'
import {
  ChevronLeft,
  ChevronRight,
  ChevronsRight,
  Pause,
  Play,
  RotateCcw,
  SkipForward,
} from 'lucide-react'
import { useCallback, useState } from 'react'
import { Button, Empty, ErrorNote, Panel, SeverityBadge, Skeleton, Tag, cx } from '../../components/ui'
import { api } from '../../lib/api/client'
import { fmtTime, ruleLabel, titleCase } from '../../lib/format'
import { type Speed, useUi } from '../../stores/ui'
import { SpatialWorkspace } from '../spatial/SpatialWorkspace'
import { useMissionCtx } from './context'
import { useAlerts, useViewedFrame } from './hooks'
import { resetMission, stepMission, usePlayLoop } from './replay'
import { type DemoRun, Welcome } from './Welcome'

export function Overview() {
  const [error, setError] = useState<unknown>(null)
  const onError = useCallback((e: unknown) => setError(e), [])
  const { id, snap } = useMissionCtx()
  const [demo, setDemo] = useState<DemoRun>(null)
  usePlayLoop(id, onError)
  const fresh = snap.counters.frames_accepted + snap.counters.frames_late === 0
  return (
    <div className="grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
      <div className="flex min-w-0 flex-col gap-3">
        {(fresh || demo) && <Welcome running={demo} setRunning={setDemo} />}
        <Counters />
        {error != null && <ErrorNote error={error} onRetry={() => setError(null)} />}
        <ReplayToolbar onError={onError} />
        <div className="grid gap-3 2xl:grid-cols-2">
          <FrameViewport />
          <SpatialWorkspace />
        </div>
      </div>
      <IncidentPanel />
    </div>
  )
}

function Counters() {
  const { snap } = useMissionCtx()
  const c = snap.counters
  const battery = snap.latest_telemetry?.battery_percent
  const items: [string, string, string?][] = [
    ['Processed frames', `${c.frames_accepted + c.frames_late}`, `of ${snap.frames_total} in scenario`],
    ['Distinct events', `${snap.events_total}`, 'episodes, not frames'],
    ['Open alerts', `${snap.alerts_open}`, `${snap.alerts_total} total`],
    ['Battery', battery == null ? 'unknown' : `${Math.round(battery)}%`, 'latest accepted telemetry'],
  ]
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {items.map(([label, value, sub]) => (
        <div key={label} className="rounded-[var(--radius-panel)] border border-line bg-panel px-3 py-2">
          <div className="text-xs text-muted">{label}</div>
          <div className="font-mono text-xl tabular-nums">{value}</div>
          {sub && <div className="text-[11px] text-muted">{sub}</div>}
        </div>
      ))}
    </div>
  )
}

const SPEEDS: Speed[] = [0.5, 1, 2, 4]

export function ReplayToolbar({ onError }: { onError: (e: unknown) => void }) {
  const qc = useQueryClient()
  const { id, snap, tz } = useMissionCtx()
  const { playing, speed, batch, stepping, setPlaying, setSpeed, setBatch, setViewIndex } = useUi()
  const { total, viewIndex, detail } = useViewedFrame()
  const [resetting, setResetting] = useState(false)
  const busy = stepping || resetting
  const cursor = viewIndex ?? Math.max(total - 1, 0)

  const step = (n: number) => stepMission(qc, id, n).catch(onError)
  const reset = async () => {
    setResetting(true)
    try {
      await resetMission(qc, id)
    } catch (e) {
      onError(e)
    } finally {
      setResetting(false)
    }
  }
  const go = (i: number) => setViewIndex(i >= total - 1 ? null : Math.max(0, i))

  return (
    <div className="flex flex-wrap items-center gap-2 rounded-[var(--radius-panel)] border border-line bg-panel px-3 py-2" role="toolbar" aria-label="Replay controls">
      <Button
        variant="primary"
        onClick={() => setPlaying(!playing)}
        disabled={snap.done || resetting}
        aria-label={playing ? 'Pause replay' : 'Play replay'}
      >
        {playing ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />}
        {playing ? 'Pause' : 'Play'}
      </Button>
      <Button onClick={() => step(1)} disabled={busy || playing || snap.done} aria-label="Process next frame">
        <SkipForward size={14} aria-hidden /> Step
      </Button>
      <Button onClick={() => step(batch)} disabled={busy || playing || snap.done} aria-label={`Process next ${batch} frames`}>
        <ChevronsRight size={14} aria-hidden /> +{batch}
      </Button>
      <select
        aria-label="Batch size"
        className="rounded border border-line bg-panel-2 px-1.5 py-1 text-xs"
        value={batch}
        onChange={(e) => setBatch(Number(e.target.value))}
      >
        {[5, 10, 20].map((b) => (
          <option key={b} value={b}>
            batch {b}
          </option>
        ))}
      </select>
      <div className="flex items-center gap-1" role="group" aria-label="Playback speed">
        {SPEEDS.map((s) => (
          <button
            key={s}
            type="button"
            aria-pressed={speed === s}
            onClick={() => setSpeed(s)}
            className={cx('rounded px-1.5 py-1 font-mono text-xs', speed === s ? 'bg-primary/20 text-primary' : 'text-muted hover:text-text')}
          >
            {s}×
          </button>
        ))}
      </div>
      <span className="mx-1 h-5 w-px bg-line" aria-hidden />
      <Button variant="ghost" onClick={() => go(cursor - 1)} disabled={total === 0 || cursor <= 0} aria-label="Previous viewed frame">
        <ChevronLeft size={16} aria-hidden />
      </Button>
      <input
        type="range"
        aria-label="Inspection cursor (viewed frame); does not change processing"
        className="min-w-40 flex-1 accent-[var(--color-primary)]"
        min={0}
        max={Math.max(total - 1, 0)}
        value={cursor}
        disabled={total === 0}
        onChange={(e) => go(Number(e.target.value))}
      />
      <Button variant="ghost" onClick={() => go(cursor + 1)} disabled={total === 0 || viewIndex === null} aria-label="Next viewed frame">
        <ChevronRight size={16} aria-hidden />
      </Button>
      <span className="font-mono text-xs tabular-nums text-muted" aria-live="polite">
        {total === 0 ? 'no frames yet' : `frame ${cursor + 1}/${total}`}
        {viewIndex !== null && ' · inspecting'}
      </span>
      <span className="font-mono text-xs tabular-nums text-muted">
        watermark {fmtTime(snap.counters.processed_watermark, tz)}
        {viewIndex !== null && detail.data && ` · viewing ${fmtTime(detail.data.frame.captured_at, tz)}`}
      </span>
      {viewIndex !== null && (
        <Button variant="ghost" onClick={() => setViewIndex(null)} className="text-xs">
          Follow latest
        </Button>
      )}
      <Button variant="danger" className="ml-auto" onClick={reset} disabled={resetting} aria-label="Reset this mission replay">
        <RotateCcw size={14} aria-hidden /> Reset
      </Button>
      {snap.done && <Tag>replay complete</Tag>}
    </div>
  )
}

function FrameViewport() {
  const { id, tz } = useMissionCtx()
  const { fid, detail } = useViewedFrame()
  const openDrawer = useUi((s) => s.openDrawer)
  const d = detail.data
  return (
    <Panel
      title="Simulated frame"
      actions={
        d && (
          <Button variant="ghost" className="text-xs" onClick={() => openDrawer({ kind: 'frame', id: d.frame.frame_id })}>
            Details
          </Button>
        )
      }
    >
      <div className="relative aspect-video w-full overflow-hidden bg-shell">
        {!fid ? (
          <Empty title="No frame processed yet">Press Play or Step to ingest the first frame.</Empty>
        ) : (
          <img
            key={fid}
            src={api.frameImageUrl(id, fid)}
            alt={`Simulated schematic for frame ${fid} (not camera footage)`}
            className="h-full w-full object-contain"
          />
        )}
      </div>
      {detail.isLoading && <Skeleton className="m-3 h-10" />}
      {d && (
        <div className="space-y-1.5 border-t border-line px-3 py-2 text-[13px]">
          <div className="flex flex-wrap items-center gap-2 font-mono text-xs text-muted">
            <span>{d.frame.frame_id}</span>
            <span>{fmtTime(d.frame.captured_at, tz, true)}</span>
            <Tag>{d.frame.status}</Tag>
            <Tag>{d.image_label}</Tag>
          </div>
          <p className="text-text">{d.frame.raw_description || <em className="text-muted">(empty description)</em>}</p>
          <div className="flex flex-wrap gap-1">
            {d.observations.length === 0 ? (
              <span className="text-xs text-muted">No objects extracted.</span>
            ) : (
              d.observations.map((o) => (
                <Tag key={o.observation_id}>
                  {[o.attributes.color, o.attributes.make, o.attributes.model, o.category].filter(Boolean).join(' ')}
                  {o.action && ` · ${o.action}`}
                  {o.zone && ` · ${titleCase(o.zone)}`}
                </Tag>
              ))
            )}
          </div>
        </div>
      )}
    </Panel>
  )
}

function IncidentPanel() {
  const { tz } = useMissionCtx()
  const alerts = useAlerts({ status: 'open' })
  const openDrawer = useUi((s) => s.openDrawer)
  const items = alerts.data?.items ?? []
  return (
    <Panel title="Open incidents" actions={<Tag>{alerts.data?.total ?? 0}</Tag>} className="xl:max-h-[calc(100vh-7rem)]">
      <ul className="min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {alerts.isLoading && <Skeleton className="m-3 h-16" />}
        {alerts.isError && <ErrorNote error={alerts.error} onRetry={() => alerts.refetch()} />}
        {alerts.isSuccess && items.length === 0 && (
          <Empty title="No open incidents">Nominal so far: no configured rule has fired in the processed frames.</Empty>
        )}
        {items.map((a) => (
          <li key={a.alert_id}>
            <button
              type="button"
              onClick={() => openDrawer({ kind: 'alert', id: a.alert_id })}
              className="flex w-full flex-col gap-1 px-3 py-2 text-left hover:bg-panel-2"
            >
              <span className="flex items-center gap-2">
                <SeverityBadge severity={a.severity} />
                <span className="text-[13px] font-medium">{ruleLabel(a.rule_id)}</span>
              </span>
              <span className="font-mono text-xs text-muted">
                {fmtTime(a.event_time, tz)} · {a.zone ? titleCase(a.zone) : 'zone unknown'}
              </span>
              <span className="line-clamp-2 text-xs text-muted">{a.rationale}</span>
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  )
}
