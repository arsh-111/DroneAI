// 2D property schematic from the same synthetic scene + accepted trail as the 3D view.
// Functional fallback: every action is also reachable from the buttons below the drawing.
import { Crosshair } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button, Tag, cx } from '../../components/ui'
import type { SpatialResponse } from '../../lib/api/client'
import { fmtTime, titleCase } from '../../lib/format'
import { useUi } from '../../stores/ui'
import { toEnu, zoneCentroid, zoneLabel } from './geo'
import { type IncidentMarker, ruleIcon, sevFill } from './incidents'

export interface TrailPoint {
  e: number
  n: number
  at: string
  gapBefore: boolean
}

const GAP_S = 60 // telemetry interruption threshold (policy-v1): longer gaps are drawn as breaks

export function trailPoints(data: SpatialResponse): TrailPoint[] {
  const out: TrailPoint[] = []
  let prevT: number | null = null
  let missing = false
  for (const t of data.snapshot.trail) {
    if (t.lat == null || t.lon == null) {
      missing = true
      continue
    }
    const ts = Date.parse(t.observed_at)
    const [e, n] = toEnu(data.scene.anchor, t.lon, t.lat)
    out.push({ e, n, at: t.observed_at, gapBefore: missing || (prevT !== null && ts - prevT > GAP_S * 1000) })
    prevT = ts
    missing = false
  }
  return out
}

/** 2D drawing plus the shared controls; `drawing` (the 3D view) replaces only the SVG. */
export function SvgProperty({ data, tz, markers, drawing }: { data: SpatialResponse; tz: string; markers: IncidentMarker[]; drawing?: ReactNode }) {
  const { scene, snapshot } = data
  const focusZone = useUi((s) => s.focusZone)
  const setFocusZone = useUi((s) => s.setFocusZone)
  const openDrawer = useUi((s) => s.openDrawer)
  const pts = trailPoints(data)
  const last = pts.at(-1)
  const latest = snapshot.trail.at(-1)
  const lastIsStale = !!latest && (latest.lat == null || latest.lon == null)
  const pad = 12
  const xs = scene.zones.flatMap((z) => z.polygon_enu.map((p) => p[0]))
  const ys = scene.zones.flatMap((z) => z.polygon_enu.map((p) => p[1]))
  const [minX, maxX, minY, maxY] = [Math.min(...xs) - pad, Math.max(...xs) + pad, Math.min(...ys) - pad, Math.max(...ys) + pad]
  const poly = (p: [number, number][]) => p.map(([e, n]) => `${e},${-n}`).join(' ')
  const segments: TrailPoint[][] = []
  for (const p of pts) {
    if (p.gapBefore || segments.length === 0) segments.push([p])
    else segments[segments.length - 1].push(p)
  }

  return (
    <div className="flex flex-col gap-2">
      {drawing ?? (
      <svg
        viewBox={`${minX} ${-maxY} ${maxX - minX} ${maxY - minY}`}
        className="aspect-[16/10] w-full rounded bg-[#0d1622]"
        role="img"
        aria-label="Synthetic property schematic with zones, drone trail and incident markers"
      >
        <defs>
          <pattern id="restricted" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="4" stroke="#f87171" strokeWidth="1" opacity="0.5" />
          </pattern>
        </defs>
        {scene.zones.map((z) => {
          const c = zoneCentroid(scene, z.zone_id) ?? [0, 0]
          const focused = focusZone === z.zone_id
          return (
            <g key={z.zone_id}>
              <polygon
                points={poly(z.polygon_enu)}
                fill={z.restricted ? 'url(#restricted)' : z.zone_id === 'perimeter' ? 'none' : '#60a5fa14'}
                stroke={focused ? '#60a5fa' : z.restricted ? '#f87171' : '#27364a'}
                strokeWidth={focused ? 1.6 : 0.8}
                strokeDasharray={z.restricted ? '3 1.5' : z.zone_id === 'perimeter' ? '2 2' : undefined}
              />
              <text x={c[0]} y={-c[1] + (z.zone_id === 'perimeter' ? -64 : 0)} fontSize="4" fill="#9baec4" textAnchor="middle">
                {zoneLabel(z)}
              </text>
            </g>
          )
        })}
        {scene.buildings.map((b) => (
          <polygon key={b.building_id} points={poly(b.footprint_enu)} fill="#182435" stroke="#9baec4" strokeWidth="0.5" opacity="0.8" />
        ))}
        <rect x={scene.dock_enu[0] - 2} y={-scene.dock_enu[1] - 2} width="4" height="4" fill="#6fbf8e" />
        {segments.map((s, i) => (
          <polyline key={i} points={s.map((p) => `${p.e},${-p.n}`).join(' ')} fill="none" stroke="#60a5fa" strokeWidth="0.8" opacity="0.8" />
        ))}
        {segments.slice(1).map((s, i) => {
          const prev = segments[i][segments[i].length - 1]
          return (
            <line key={`gap${i}`} x1={prev.e} y1={-prev.n} x2={s[0].e} y2={-s[0].n} stroke="#f5b74a" strokeWidth="0.6" strokeDasharray="1.5 1.5" />
          )
        })}
        {markers.map((m) => {
          const Icon = ruleIcon(m.ruleId)
          return (
            <g key={m.id} className="cursor-pointer" onClick={() => openDrawer({ kind: 'alert', id: m.id })} data-rule={m.ruleId}>
              <title>{m.label}</title>
              <circle cx={m.e} cy={-m.n - 7} r="4.2" fill={sevFill(m.severity)} stroke="#0b111b" strokeWidth="0.6" />
              {m.severity === 'CRITICAL' && <circle cx={m.e} cy={-m.n - 7} r="5" fill="none" stroke="#e5edf7" strokeWidth="0.5" />}
              <Icon x={m.e - 3} y={-m.n - 10} width={6} height={6} color="#0b111b" strokeWidth={2.4} aria-hidden />
            </g>
          )
        })}
        {last && (
          <g>
            <circle cx={last.e} cy={-last.n} r="2.6" fill={lastIsStale ? 'none' : '#e5edf7'} stroke="#e5edf7" strokeWidth="0.8" />
            <text x={last.e + 4} y={-last.n + 1.2} fontSize="3.6" fill="#e5edf7">
              {lastIsStale ? 'drone (last known)' : 'drone'}
            </text>
          </g>
        )}
      </svg>
      )}
      <div className="flex flex-wrap items-center gap-1 text-xs text-muted">
        <Tag>synthetic geometry</Tag>
        <Tag>trail: {pts.length} accepted samples ≤ {snapshot.inspection_time ? `cursor ${fmtTime(snapshot.inspection_time, tz)}` : 'watermark'}</Tag>
        {segments.length > 1 && <Tag className="text-sev-warn">{segments.length - 1} telemetry gap(s), dashed</Tag>}
        {!last && <Tag>no position yet</Tag>}
      </div>
      <div className="flex flex-wrap gap-1" aria-label="Zones">
        {scene.zones.map((z) => (
          <button
            key={z.zone_id}
            type="button"
            aria-pressed={focusZone === z.zone_id}
            onClick={() => setFocusZone(focusZone === z.zone_id ? null : z.zone_id)}
            className={cx(
              'rounded border px-1.5 py-0.5 text-[11px]',
              focusZone === z.zone_id ? 'border-primary text-primary' : 'border-line text-muted hover:text-text',
            )}
          >
            <Crosshair size={10} className="mr-1 inline" aria-hidden />
            {titleCase(z.zone_id)}
            {z.restricted ? ' (restricted)' : ''}
          </button>
        ))}
      </div>
      {markers.length > 0 && (
        <div className="flex flex-wrap gap-1" aria-label="Incident markers">
          {markers.map((m) => {
            const Icon = ruleIcon(m.ruleId)
            return (
              <Button key={m.id} variant="ghost" className="!px-1.5 !py-0.5 text-[11px]" onClick={() => openDrawer({ kind: 'alert', id: m.id })}>
                <Icon size={11} aria-hidden /> {m.label}
              </Button>
            )
          })}
        </div>
      )}
    </div>
  )
}
