import { useEffect, useState } from 'react'
import { getHealth } from './lib/api/client'

type ApiState = { kind: 'checking' } | { kind: 'ok'; version: string } | { kind: 'down' }

function ApiStatus({ state }: { state: ApiState }) {
  const map = {
    checking: { dot: 'bg-muted', label: 'API: checking…' },
    ok: { dot: 'bg-sev-ok', label: `API: connected${state.kind === 'ok' ? ` (v${state.version})` : ''}` },
    down: { dot: 'bg-sev-high', label: 'API: unreachable' },
  }[state.kind]
  return (
    <span role="status" className="flex items-center gap-2 text-xs text-muted">
      <span aria-hidden className={`h-2 w-2 rounded-full ${map.dot}`} />
      {map.label}
    </span>
  )
}

export default function App() {
  const [api, setApi] = useState<ApiState>({ kind: 'checking' })

  useEffect(() => {
    const ctrl = new AbortController()
    getHealth(ctrl.signal)
      .then((h) => setApi({ kind: 'ok', version: h.version }))
      .catch(() => {
        if (!ctrl.signal.aborted) setApi({ kind: 'down' })
      })
    return () => ctrl.abort()
  }, [])

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line bg-panel px-4 py-3">
        <h1 className="text-xl font-semibold tracking-tight">SentinelAI</h1>
        <span className="rounded-[var(--radius-panel)] border border-line bg-panel-2 px-2 py-0.5 font-mono text-xs text-muted">
          SIMULATION / REPLAY
        </span>
        <div className="ml-auto">
          <ApiStatus state={api} />
        </div>
      </header>
      <main className="p-4 text-muted">
        <p>Scaffold only. The mission console is built in Phase 4.</p>
      </main>
    </div>
  )
}
