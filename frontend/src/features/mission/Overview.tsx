import * as Tabs from '@radix-ui/react-tabs'
import { useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, ChevronsRight, Pause, Play, RotateCcw, SkipForward } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Button, Empty, ErrorNote, SeverityBadge, Skeleton, cx } from '../../components/ui'
import { api } from '../../lib/api/client'
import { fmtTime, ruleLabel, titleCase } from '../../lib/format'
import { type Speed, useUi } from '../../stores/ui'
import { AlertDetailBody } from '../incidents/AlertDetail'
import { sevBar } from '../incidents/alertBits'
import { openAlert } from '../incidents/openAlert'
import { SpatialWorkspace } from '../spatial/SpatialWorkspace'
import { CannotDo } from './CannotDo'
import { useMissionCtx } from './context'
import { useAlerts, useViewedFrame } from './hooks'
import { PatrolSummary } from './PatrolSummary'
import { resetMission, stepMission, usePlayLoop } from './replay'
import { Timeline } from './Timeline'
import { type DemoRun, Welcome } from './Welcome'

export function Overview() {
  const [error, setError] = useState<unknown>(null)
  const onError = useCallback((e: unknown) => setError(e), [])
  const { id, snap } = useMissionCtx()
  const [demo, setDemo] = useState<DemoRun>(null)
  usePlayLoop(id, onError)
  const fresh = snap.counters.frames_accepted + snap.counters.frames_late === 0
  const welcome = fresh || demo !== null
  return (
    <div className="mx-auto flex max-w-[1600px] flex-col gap-3">
      <StatusLine />
      {/* The welcome panel comes first so Run demo is the first control after the skip link. */}
      {welcome ? <Welcome running={demo} setRunning={setDemo} /> : <PatrolSummary />}
      {error != null && <ErrorNote error={error} onRetry={() => setError(null)} />}
      <ReplayToolbar onError={onError} />
      <Timeline />
      {!fresh && (
        <div className="grid gap-3 xl:grid-cols-[360px_minmax(0,1fr)]">
          <NeedsAttention />
          <DetailPanel />
        </div>
      )}
      <Supporting />
      <CannotDo />
    </div>
  )
}

/** Counts as one sentence, every number from the snapshot. */
function StatusLine() {
  const { snap, tz } = useMissionCtx()
  const c = snap.counters
  const processed = c.frames_accepted + c.frames_late
  const battery = snap.latest_telemetry?.battery_percent
  const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`
  return (
    <p className="text-sm tabular-nums" aria-live="polite">
      {processed === 0 ? (
        <>Nothing replayed yet. The scenario has {snap.frames_total} frames.</>
      ) : (
        <>
          Replayed {processed} of {snap.frames_total} frames, up to {fmtTime(c.processed_watermark, tz)}.{' '}
          {plural(snap.events_total, 'distinct event', 'distinct events')} and {plural(snap.alerts_open, 'open alert', 'open alerts')} so far
          {snap.alerts_total > snap.alerts_open && ` (${snap.alerts_total} in total)`}.{' '}
          {battery == null ? 'Drone battery unknown.' : `Drone battery ${Math.round(battery)}%.`}
          {snap.done && ' Replay complete.'}
        </>
      )}
    </p>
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
    <div className="flex flex-wrap items-center gap-2 border border-line bg-panel px-3 py-2" role="toolbar" aria-label="Replay controls">
      <Button variant="primary" onClick={() => setPlaying(!playing)} disabled={snap.done || resetting} aria-label={playing ? 'Pause replay' : 'Play replay'}>
        {playing ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />}
        {playing ? 'Pause' : 'Play'}
      </Button>
      <Button onClick={() => step(1)} disabled={busy || playing || snap.done} aria-label="Process next frame">
        <SkipForward size={14} aria-hidden /> Next frame
      </Button>
      <Button onClick={() => step(batch)} disabled={busy || playing || snap.done} aria-label={`Process next ${batch} frames`}>
        <ChevronsRight size={14} aria-hidden /> Next {batch}
      </Button>
      <select
        aria-label="Frames per step"
        className="rounded-[var(--radius-panel)] border border-edge bg-panel-2 px-1.5 py-1 text-xs"
        value={batch}
        onChange={(e) => setBatch(Number(e.target.value))}
      >
        {[5, 10, 20].map((b) => (
          <option key={b} value={b}>
            {b} frames per step
          </option>
        ))}
      </select>
      <div className="flex items-center gap-1" role="group" aria-label="Playback speed">
        {SPEEDS.map((s) => (
          <button
            key={s}
            type="button"
            aria-pressed={speed === s}
            aria-label={`Speed ${s}×`}
            onClick={() => setSpeed(s)}
            className={cx('rounded-[var(--radius-panel)] px-1.5 py-1 text-xs tabular-nums', speed === s ? 'bg-panel-2 font-semibold text-text ring-1 ring-edge' : 'text-muted hover:text-text')}
          >
            {s}×
          </button>
        ))}
      </div>
      <span className="mx-1 hidden h-5 w-px bg-line sm:block" aria-hidden />
      <div className="flex min-w-56 flex-1 items-center gap-1">
        <Button variant="ghost" onClick={() => go(cursor - 1)} disabled={total === 0 || cursor <= 0} aria-label="Previous frame">
          <ChevronLeft size={16} aria-hidden />
        </Button>
        <input
          type="range"
          aria-label="Frame to view (does not change the replay)"
          className="min-w-24 flex-1 accent-[var(--signal)]"
          min={0}
          max={Math.max(total - 1, 0)}
          value={cursor}
          disabled={total === 0}
          onChange={(e) => go(Number(e.target.value))}
        />
        <Button variant="ghost" onClick={() => go(cursor + 1)} disabled={total === 0 || viewIndex === null} aria-label="Next frame to view">
          <ChevronRight size={16} aria-hidden />
        </Button>
      </div>
      <span className="text-xs tabular-nums text-muted" aria-live="polite">
        {total === 0
          ? 'No frames yet'
          : viewIndex === null
            ? `Viewing the latest frame (${total} of ${total})`
            : `Viewing frame ${cursor + 1} of ${total}${detail.data ? `, ${fmtTime(detail.data.frame.captured_at, tz)}` : ''}`}
      </span>
      {viewIndex !== null && (
        <Button variant="ghost" onClick={() => setViewIndex(null)} className="text-xs">
          Back to latest
        </Button>
      )}
      <Button variant="danger" className="ml-auto" onClick={reset} disabled={resetting}>
        <RotateCcw size={14} aria-hidden /> Reset replay
      </Button>
    </div>
  )
}

function NeedsAttention() {
  const { tz } = useMissionCtx()
  const alerts = useAlerts({ status: 'open' })
  const selected = useUi((s) => s.selectedAlert)
  const items = alerts.data?.items ?? []
  return (
    <section aria-labelledby="needs-attention" className="flex min-w-0 flex-col border border-line bg-panel xl:max-h-[70vh]">
      <h2 id="needs-attention" className="border-b border-line px-3 py-2 font-display text-lg font-semibold">
        Needs attention{alerts.data ? ` (${alerts.data.total})` : ''}
      </h2>
      <ul className="min-h-0 flex-1 overflow-y-auto">
        {alerts.isLoading && <Skeleton className="m-3 h-16" />}
        {alerts.isError && (
          <li className="p-2">
            <ErrorNote error={alerts.error} onRetry={() => alerts.refetch()} />
          </li>
        )}
        {alerts.isSuccess && items.length === 0 && (
          <li>
            <Empty title="Nothing needs attention">No rule has fired in the frames replayed so far. Continue the replay to keep watching.</Empty>
          </li>
        )}
        {items.map((a) => (
          <li key={a.alert_id} className="border-b border-line last:border-b-0">
            <button
              type="button"
              aria-current={selected === a.alert_id ? 'true' : undefined}
              onClick={() => openAlert(a.alert_id, true)}
              className={cx('flex w-full gap-3 text-left hover:bg-panel-2', selected === a.alert_id && 'bg-panel-2')}
            >
              <span aria-hidden className={cx('w-[3px] shrink-0 self-stretch', sevBar(a.severity))} />
              <span className="flex min-w-0 flex-1 flex-col gap-1 py-2 pr-3">
                <span className="flex flex-wrap items-center gap-2">
                  <SeverityBadge severity={a.severity} />
                  <span className="text-xs tabular-nums text-muted">{fmtTime(a.event_time, tz)}</span>
                </span>
                <span className="text-sm font-semibold">{ruleLabel(a.rule_id)}</span>
                <span className="text-xs text-muted">
                  {a.zone ? titleCase(a.zone) : 'Zone unknown'}, {a.evidence.length} evidence {a.evidence.length === 1 ? 'record' : 'records'}
                </span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** Wide screens: the selected (or newest open) alert inline. Narrow screens open the sheet instead. */
function DetailPanel() {
  const selected = useUi((s) => s.selectedAlert)
  const alerts = useAlerts({ status: 'open' })
  const shown = selected ?? alerts.data?.items[0]?.alert_id ?? null
  return (
    <section aria-label="Alert detail" className="hidden min-w-0 border border-line bg-panel p-4 xl:block">
      {shown ? (
        <AlertDetailBody aid={shown} />
      ) : (
        <Empty title="No alert to show">When a rule fires, its evidence appears here. Continue the replay, or open Incidents for closed alerts.</Empty>
      )}
    </section>
  )
}

const tabCls =
  'border-b-2 border-transparent px-3 py-1.5 text-sm text-muted hover:text-text data-[state=active]:border-primary data-[state=active]:font-semibold data-[state=active]:text-text'

function Supporting() {
  return (
    <Tabs.Root defaultValue="frame" className="border border-line bg-panel">
      <Tabs.List aria-label="Frame, map and drone status" className="flex gap-1 overflow-x-auto border-b border-line px-2">
        <Tabs.Trigger value="frame" className={tabCls}>
          Frame
        </Tabs.Trigger>
        <Tabs.Trigger value="map" className={tabCls}>
          Map
        </Tabs.Trigger>
        <Tabs.Trigger value="drone" className={tabCls}>
          Drone status
        </Tabs.Trigger>
      </Tabs.List>
      <Tabs.Content value="frame" className="focus:outline-none">
        <FrameViewport />
      </Tabs.Content>
      <Tabs.Content value="map" className="p-0 focus:outline-none">
        <SpatialWorkspace />
      </Tabs.Content>
      <Tabs.Content value="drone" className="focus:outline-none">
        <DroneStatus />
      </Tabs.Content>
    </Tabs.Root>
  )
}

function FrameViewport() {
  const { id, tz } = useMissionCtx()
  const { fid, detail } = useViewedFrame()
  const openDrawer = useUi((s) => s.openDrawer)
  const d = detail.data
  return (
    <div className="grid gap-3 p-3 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="relative aspect-video w-full overflow-hidden bg-shell">
        {!fid ? (
          <Empty title="No frame processed yet">Run the demo, or press Play to replay the patrol.</Empty>
        ) : (
          <img key={fid} src={api.frameImageUrl(id, fid)} alt={`Simulated schematic for frame ${fid} (not camera footage)`} className="h-full w-full object-contain" />
        )}
      </div>
      {detail.isLoading && <Skeleton className="h-24" />}
      {d && (
        <div className="space-y-2 text-sm">
          <p className="text-xs tabular-nums text-muted">
            {fmtTime(d.frame.captured_at, tz, true)}, frame {d.frame.frame_id}
            {d.frame.status !== 'accepted' && `, ${d.frame.status}`}
          </p>
          <p>{d.frame.raw_description || <em className="text-muted">(no description)</em>}</p>
          <p className="text-xs text-muted">
            {d.observations.length === 0
              ? 'Nothing recognised in this description.'
              : `Recognised: ${d.observations
                  .map((o) => [o.attributes.color, o.attributes.make, o.attributes.model, o.category].filter(Boolean).join(' ') + (o.zone ? ` at ${titleCase(o.zone)}` : ''))
                  .join('; ')}.`}
          </p>
          <Button onClick={() => openDrawer({ kind: 'frame', id: d.frame.frame_id })}>Open frame details</Button>
        </div>
      )}
    </div>
  )
}

function DroneStatus() {
  const { snap, tz } = useMissionCtx()
  const t = snap.latest_telemetry
  if (!t) return <Empty title="No drone telemetry yet">Telemetry appears once the replay processes its first sample.</Empty>
  const unknown = 'unknown'
  const rows: [string, string][] = [
    ['Reported at', fmtTime(t.observed_at, tz, true)],
    ['State', t.drone_state ?? unknown],
    ['Over zone', t.zone ? titleCase(t.zone) : unknown],
    ['Battery', t.battery_percent == null ? unknown : `${t.battery_percent}%`],
    ['Altitude', t.altitude_m == null ? unknown : `${t.altitude_m} m above the synthetic ground`],
    ['Heading', t.heading_deg == null ? unknown : `${t.heading_deg}°`],
  ]
  return (
    <dl className="grid max-w-xl grid-cols-[max-content_1fr] gap-x-4 gap-y-1 p-3 text-sm tabular-nums">
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-muted">{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
      <dd className="col-span-2 pt-1 text-xs text-muted">Latest accepted telemetry. Missing values are shown as unknown, never as zero.</dd>
    </dl>
  )
}
