import { useQuery } from '@tanstack/react-query'
import { Bot, LayoutDashboard, Moon, Search, ShieldAlert, Sun } from 'lucide-react'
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
import { fmtTime, modeLabel, titleCase, tzLabel } from '../lib/format'
import { applyTheme, currentTheme, type Theme } from '../lib/theme'
import { useUi } from '../stores/ui'
import { PATHS, navigate, useLocation, type View } from './router'

const NAV: { view: View; label: string; Icon: typeof Bot }[] = [
  { view: 'overview', label: 'Overview', Icon: LayoutDashboard },
  { view: 'incidents', label: 'Incidents', Icon: ShieldAlert },
  { view: 'frames', label: 'Search', Icon: Search },
  { view: 'analyst', label: 'Analyst', Icon: Bot },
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
    <div className="flex h-full min-h-0 flex-col">
      {/* First tab stop on every page. */}
      <a
        href="#main"
        className="fixed top-2 left-2 z-50 -translate-y-[300%] border border-edge bg-panel px-3 py-2 font-semibold text-primary focus:translate-y-0"
      >
        Skip to content
      </a>
      {snap.data && id ? (
        <MissionContext.Provider value={{ id, snap: snap.data, tz: snap.data.mission.display_timezone }}>
          <TopBar replaced={!!boot.data?.replaced} />
          <div className="flex min-h-0 min-w-0 flex-1 flex-col lg:flex-row">
            <SideNav view={view} />
            <main id="main" tabIndex={-1} className="min-h-0 min-w-0 flex-1 overflow-y-auto p-3 focus:outline-none">
              {view === 'overview' && <Overview />}
              {view === 'incidents' && <IncidentsView />}
              {view === 'frames' && <ExplorerView />}
              {view === 'analyst' && <AnalystView />}
            </main>
          </div>
          <DrawerHost />
        </MissionContext.Provider>
      ) : (
        <main id="main" tabIndex={-1} className="p-4 focus:outline-none">
          <p className="font-display text-xl font-semibold">SentinelAI</p>
          {boot.isError || snap.isError ? (
            <div className="mt-3 max-w-xl">
              <ErrorNote error={boot.error ?? snap.error} onRetry={() => (boot.isError ? boot.refetch() : snap.refetch())} />
            </div>
          ) : (
            <Starting />
          )}
        </main>
      )}
    </div>
  )
}

/** First load. After 3 s say plainly that the server may be waking up; the page continues by itself. */
function Starting() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), 3000)
    return () => clearTimeout(t)
  }, [])
  return (
    <div className="mt-3 max-w-xl space-y-3" aria-busy="true">
      <p role="status">
        {slow
          ? 'The server is waking up. After a quiet spell the first visit can take a little while; this page continues on its own.'
          : 'Preparing a simulated patrol for you…'}
      </p>
      <Skeleton className="h-24" />
    </div>
  )
}

/** Text labels at every width (icons alone are never the only name). A tab row below 1024 px. */
function SideNav({ view }: { view: View }) {
  return (
    <nav aria-label="Main" className="flex shrink-0 gap-1 overflow-x-auto border-b border-line bg-panel px-2 py-1.5 lg:w-44 lg:flex-col lg:border-r lg:border-b-0 lg:py-3">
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
            'flex shrink-0 items-center gap-2 rounded-[var(--radius-panel)] border-l-2 px-2 py-1.5 text-sm',
            view === v ? 'border-primary bg-panel-2 font-semibold text-text' : 'border-transparent text-muted hover:bg-panel-2 hover:text-text',
          )}
        >
          <Icon size={16} aria-hidden className="hidden sm:block" />
          {label}
        </a>
      ))}
    </nav>
  )
}

function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(currentTheme)
  const next: Theme = theme === 'dark' ? 'light' : 'dark'
  return (
    <Button
      variant="ghost"
      className="!px-1.5 !py-1"
      onClick={() => {
        applyTheme(next, true)
        setTheme(next)
      }}
      aria-label={`Switch to ${next} theme`}
      title={`Switch to ${next} theme`}
    >
      {theme === 'dark' ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />}
    </Button>
  )
}

function TopBar({ replaced }: { replaced: boolean }) {
  const { snap, tz } = useMissionCtx()
  const { view } = useLocation()
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => api.health(signal), refetchInterval: 30_000 })
  const scenarios = useQuery({ queryKey: ['scenarios'], queryFn: ({ signal }) => api.scenarios(signal), staleTime: Infinity })
  const [switching, setSwitching] = useState(false)
  const [switchError, setSwitchError] = useState<unknown>(null)
  const t = snap.latest_telemetry
  const at = snap.counters.processed_watermark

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
    <header className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-b border-line bg-panel px-3 py-2 text-xs">
      <span className="font-display text-lg leading-none font-semibold">SentinelAI</span>
      <span className="rounded-[var(--radius-panel)] border border-sev-warn px-1.5 py-0.5 font-semibold text-sev-warn">Simulated replay</span>
      <label className="flex min-w-0 items-center gap-1.5">
        <span className="text-muted">Mission</span>
        <select
          aria-label="Scenario"
          className="min-w-0 max-w-full sm:max-w-80 rounded-[var(--radius-panel)] border border-edge bg-panel-2 px-1.5 py-1 text-xs"
          value={snap.mission.scenario_id}
          disabled={switching}
          onChange={(e) => switchTo(e.target.value)}
        >
          {(scenarios.data?.scenarios ?? [{ scenario_id: snap.mission.scenario_id, title: snap.mission.scenario_id }]).map((s) => (
            <option key={s.scenario_id} value={s.scenario_id}>
              {s.title} ({s.scenario_id})
            </option>
          ))}
        </select>
      </label>
      <span className="tabular-nums" title="Time of the latest processed frame, in the property's time zone">
        {at ? (
          <>
            Replayed to {fmtTime(at, tz, true)} <span className="text-muted">{tzLabel(tz, at)}</span>
          </>
        ) : (
          <span className="text-muted">Not started</span>
        )}
      </span>
      <span>
        Drone {t ? t.drone_state : 'status unknown'}
        {t?.zone && <span className="text-muted"> over {titleCase(t.zone)}</span>}
      </span>
      <span className="ml-auto flex items-center gap-3">
        <span role="status" className={cx(health.isError && 'font-semibold text-sev-high')}>
          {health.isError ? 'Server unreachable' : health.data ? 'Connected' : 'Checking server…'}
        </span>
        {health.data && (
          <span className="rounded-[var(--radius-panel)] border border-edge px-1.5 py-0.5" title="How answers are produced right now; each answer shows its own mode">
            {modeLabel(health.data.reasoning_mode, health.data.reasoning_provider, health.data.reasoning_reason)}
          </span>
        )}
        <ThemeToggle />
      </span>
      {replaced && <span className="w-full text-sev-warn">The mission in the link was not found for this session; a new default mission was created.</span>}
      {switchError != null && <ErrorNote error={switchError} />}
    </header>
  )
}
