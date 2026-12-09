import { useQuery } from '@tanstack/react-query'
import { Bot, Film, LayoutDashboard, ShieldAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button, ErrorNote, Skeleton, cx } from '../components/ui'
import { AnalystView } from '../features/analyst/AnalystView'
import { ExplorerView } from '../features/explorer/ExplorerView'
import { DrawerHost } from '../features/incidents/Drawers'
import { IncidentsView } from '../features/incidents/IncidentsView'
import { MissionContext, useMissionCtx } from '../features/mission/context'
import { Overview } from '../features/mission/Overview'
import { useBootstrap, useSnapshot } from '../features/mission/replay'
import { api } from '../lib/api/client'
import { fmtTime, modeLabel, tzLabel } from '../lib/format'
import { useUi } from '../stores/ui'
import { PATHS, navigate, useLocation, type View } from './router'

const NAV: { view: View; label: string; Icon: typeof Bot }[] = [
  { view: 'overview', label: 'Overview', Icon: LayoutDashboard },
  { view: 'incidents', label: 'Incidents', Icon: ShieldAlert },
  { view: 'frames', label: 'Frame Explorer', Icon: Film },
  { view: 'analyst', label: 'AI Analyst', Icon: Bot },
]

export default function App() {
  const { view, missionId } = useLocation()
  const boot = useBootstrap(missionId)
  const id = boot.data?.missionId ?? null
  const snap = useSnapshot(id)

  useEffect(() => {
    if (id && id !== missionId) navigate(view, id, true) // keep ?m= in the URL for reload/deep links
  }, [id, missionId, view])

  return (
    <div className="flex h-full min-h-0 flex-col md:flex-row">
      <nav aria-label="Main" className="flex shrink-0 gap-1 border-b border-line bg-panel px-2 py-2 md:w-52 md:flex-col md:border-r md:border-b-0">
        <div className="hidden px-2 pb-3 text-lg font-semibold tracking-tight md:block">SentinelAI</div>
        {NAV.map(({ view: v, label, Icon }) => (
          <a
            key={v}
            href={PATHS[v]}
            onClick={(e) => {
              e.preventDefault()
              navigate(v)
            }}
            aria-current={view === v ? 'page' : undefined}
            className={cx(
              'flex items-center gap-2 rounded-[var(--radius-panel)] px-2 py-1.5 text-[13px]',
              view === v ? 'bg-primary/15 text-primary' : 'text-muted hover:bg-panel-2 hover:text-text',
            )}
          >
            <Icon size={16} aria-hidden />
            <span className="sr-only sm:not-sr-only">{label}</span>
          </a>
        ))}
      </nav>
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        {snap.data && id ? (
          <MissionContext.Provider value={{ id, snap: snap.data, tz: snap.data.mission.display_timezone }}>
            <TopStrip replaced={!!boot.data?.replaced} />
            <main className="min-h-0 flex-1 overflow-y-auto p-3">
              {view === 'overview' && <Overview />}
              {view === 'incidents' && <IncidentsView />}
              {view === 'frames' && <ExplorerView />}
              {view === 'analyst' && <AnalystView />}
            </main>
            <DrawerHost />
          </MissionContext.Provider>
        ) : (
          <main className="p-4">
            {boot.isError || snap.isError ? (
              <ErrorNote error={boot.error ?? snap.error} onRetry={() => (boot.isError ? boot.refetch() : snap.refetch())} />
            ) : (
              <div className="space-y-3" aria-busy="true">
                <p className="text-muted">Loading synthetic mission…</p>
                <Skeleton className="h-24" />
                <Skeleton className="aspect-video max-w-3xl" />
              </div>
            )}
          </main>
        )}
      </div>
    </div>
  )
}


function TopStrip({ replaced }: { replaced: boolean }) {
  const { snap, tz } = useMissionCtx()
  const { view } = useLocation()
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => api.health(signal), refetchInterval: 30_000 })
  const scenarios = useQuery({ queryKey: ['scenarios'], queryFn: ({ signal }) => api.scenarios(signal), staleTime: Infinity })
  const [switching, setSwitching] = useState(false)
  const [switchError, setSwitchError] = useState<unknown>(null)
  const t = snap.latest_telemetry

  const switchTo = async (scenario: string) => {
    setSwitching(true)
    setSwitchError(null)
    try {
      const s = await api.createMission(scenario)
      useUi.getState().newEpoch()
      navigate(view, s.mission.mission_id)
    } catch (e) {
      setSwitchError(e)
    } finally {
      setSwitching(false)
    }
  }

  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-panel px-3 py-2 text-xs">
      <label className="flex items-center gap-2">
        <span className="text-muted">Mission</span>
        <select
          aria-label="Scenario"
          className="rounded border border-line bg-panel-2 px-1.5 py-1 text-[13px]"
          value={snap.mission.scenario_id}
          disabled={switching}
          onChange={(e) => switchTo(e.target.value)}
        >
          {(scenarios.data?.scenarios ?? [{ scenario_id: snap.mission.scenario_id, title: snap.mission.scenario_id }]).map((s) => (
            <option key={s.scenario_id} value={s.scenario_id}>
              {s.scenario_id} · {s.title}
            </option>
          ))}
        </select>
      </label>
      {snap.mission.scenario_id !== 'D2' && (
        <Button variant="ghost" className="!py-0.5 text-xs" disabled={switching} onClick={() => switchTo('D2')}>
          Switch to D2 (truck visits)
        </Button>
      )}
      <span className="rounded border border-line bg-panel-2 px-2 py-0.5 font-mono font-semibold tracking-wide text-sev-warn">SIMULATION / REPLAY</span>
      <span className="font-mono tabular-nums" title="Processed watermark: latest accepted frame time">
        {fmtTime(snap.counters.processed_watermark, tz, true)} <span className="text-muted">{tzLabel(tz, snap.counters.processed_watermark)}</span>
      </span>
      <span>
        Drone: <span className="font-mono">{t ? t.drone_state : 'unknown'}</span>
        {t?.zone && <span className="text-muted"> · {t.zone}</span>}
      </span>
      <span className="ml-auto flex items-center gap-3">
        <span role="status" className="flex items-center gap-1.5">
          <span
            aria-hidden
            className={cx('h-2 w-2 rounded-full', health.isError ? 'bg-sev-high' : health.data ? 'bg-sev-ok' : 'bg-muted')}
          />
          {health.isError ? 'API: unreachable' : health.data ? `API: connected (v${health.data.version})` : 'API: checking…'}
        </span>
        {health.data && (
          <span className="rounded border border-line px-1.5 py-0.5" title="Startup reasoning mode; each answer shows its own mode">
            {modeLabel(health.data.reasoning_mode, health.data.reasoning_provider, health.data.reasoning_reason)}
          </span>
        )}
      </span>
      {replaced && <span className="w-full text-sev-warn">The mission in the link was not found for this session; a new default mission was created.</span>}
      {switchError != null && <ErrorNote error={switchError} />}
    </header>
  )
}

