import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Component, type ReactNode, Suspense, lazy, useCallback, useMemo, useState } from 'react'
import { Button, ErrorNote, Panel, Skeleton, cx } from '../../components/ui'
import { api } from '../../lib/api/client'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { useAlerts, useViewedFrame } from '../mission/hooks'
import { missionKey } from '../mission/replay'
import { SvgProperty } from './SvgProperty'
import { incidentMarkers } from './incidents'

// Cesium (~4 MB) loads only when the 3D view is opened.
const CesiumView = lazy(() => import('./CesiumView'))

/** Spatial snapshot at the inspection cursor (or the watermark when following live). */
function useSpatial() {
  const { id } = useMissionCtx()
  const { viewIndex, detail } = useViewedFrame()
  const at = viewIndex === null ? null : (detail.data?.frame.captured_at ?? null)
  return useQuery({
    queryKey: [...missionKey(id), 'spatial', at],
    queryFn: ({ signal }) => api.spatial(id, at, signal),
    placeholderData: keepPreviousData,
  })
}

/** Chunk/asset load failures fall back to the SVG view. */
class LoadBoundary extends Component<{ onFail: (r: string) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  componentDidCatch(e: unknown) {
    this.props.onFail(`3D module failed to load (${e instanceof Error ? e.message : 'error'})`)
  }
  render() {
    return this.state.failed ? null : this.props.children
  }
}

export function SpatialWorkspace() {
  const { tz } = useMissionCtx()
  const q = useSpatial()
  const alerts = useAlerts()
  // Alert times place drone-health markers; only alerts already in the (cursor-bounded) snapshot are drawn.
  const markers = useMemo(() => {
    const times = Object.fromEntries((alerts.data?.items ?? []).map((a) => [a.alert_id, a.event_time]))
    return q.data ? incidentMarkers(q.data, times) : []
  }, [q.data, alerts.data])
  const mode = useUi((s) => s.spatialMode)
  const setMode = useUi((s) => s.setSpatialMode)
  const [failure, setFailure] = useState<string | null>(null)
  const [readyMs, setReadyMs] = useState<number | null>(null)
  const [command, setCommand] = useState<{ kind: 'home' | 'drone'; n: number } | null>(null)
  const onFail = useCallback(
    (r: string) => {
      setFailure(r)
      setMode('2d')
    },
    [setMode],
  )
  const onReady = useCallback((ms: number) => setReadyMs(ms), [])
  const is3d = mode === '3d' && !failure
  const tab = (m: '2d' | '3d', label: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={mode === m}
      disabled={m === '3d' && !!failure}
      onClick={() => setMode(m)}
      className={cx('rounded px-2 py-0.5 text-xs disabled:opacity-40', mode === m ? 'bg-primary/15 text-primary' : 'text-muted hover:text-text')}
    >
      {label}
    </button>
  )

  return (
    <Panel
      title="Property map"
      actions={
        <div role="tablist" aria-label="Map mode" className="flex gap-1">
          {tab('2d', '2D schematic')}
          {tab('3d', '3D property')}
        </div>
      }
    >
      <div className="flex flex-col gap-2 p-3">
        {failure && (
          <p role="status" className="rounded border border-sev-warn/50 bg-sev-warn/10 px-2 py-1 text-xs text-sev-warn">
            {failure}. Showing the 2D schematic with the same data and actions.
          </p>
        )}
        {q.isLoading && <Skeleton className="aspect-[16/10] w-full" />}
        {q.isError && <ErrorNote error={q.error} onRetry={() => q.refetch()} />}
        {q.data && (
          <SvgProperty
            data={q.data}
            tz={tz}
            markers={markers}
            drawing={
              is3d ? (
                <LoadBoundary onFail={onFail}>
                  <Suspense fallback={<Skeleton className="aspect-[16/10] w-full" />}>
                    <CesiumView data={q.data} markers={markers} onFail={onFail} onReady={onReady} command={command} />
                  </Suspense>
                </LoadBoundary>
              ) : undefined
            }
          />
        )}
        {is3d && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <Button className="!py-0.5 text-xs" onClick={() => setCommand({ kind: 'home', n: (command?.n ?? 0) + 1 })}>
              Reset view
            </Button>
            <Button className="!py-0.5 text-xs" onClick={() => setCommand({ kind: 'drone', n: (command?.n ?? 0) + 1 })}>
              Focus drone
            </Button>
            <span>Drag to orbit, right-drag to zoom. Token-free synthetic scene; no map tiles.</span>
            {readyMs !== null && <span className="font-mono">viewer init {readyMs} ms</span>}
          </div>
        )}
      </div>
    </Panel>
  )
}
