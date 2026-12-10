// Incident markers shared by the 2D schematic and the 3D view: one icon per rule, placed at the
// zone centroid ("approximate zone location") or, for drone-health alerts that have no zone, at
// the drone's last accepted position at or before the alert time. Never a detected object location.
import { BatteryLow, BatteryWarning, CircleAlert, Flame, Lock, type LucideIcon, PersonStanding, Truck, WifiOff } from 'lucide-react'
import type { SpatialResponse } from '../../lib/api/client'
import { ruleLabel } from '../../lib/format'
import { zoneCentroid } from './geo'
import { trailPoints } from './SvgProperty'

export const RULE_ICON: Record<string, LucideIcon> = {
  night_loitering: PersonStanding,
  restricted_entry: Lock,
  repeat_vehicle_visit: Truck,
  fire_smoke: Flame,
  battery_low: BatteryLow,
  battery_critical: BatteryWarning,
  telemetry_interruption: WifiOff,
}
export const ruleIcon = (ruleId: string): LucideIcon => RULE_ICON[ruleId] ?? CircleAlert

// The map background is dark in both themes, so these use the dark-theme severity colours.
const SEV_FILL: Record<string, string> = { CRITICAL: '#f08a7e', HIGH: '#f08a7e', MEDIUM: '#e3b25a', INFO: '#86b8ea' }
export const sevFill = (severity: string) => SEV_FILL[severity] ?? '#f08a7e'

export interface IncidentMarker {
  id: string
  ruleId: string
  severity: string
  e: number
  n: number
  where: 'zone' | 'drone'
  /** Accessible and visible text: rule plus how the position was chosen. */
  label: string
}

const SPREAD_M = 9 // markers that share a spot are spread east-west so each stays clickable

/** `eventTimes` maps alert_id -> event_time (from the alerts list); health alerts need it. */
export function incidentMarkers(data: SpatialResponse, eventTimes: Record<string, string>): IncidentMarker[] {
  const pts = trailPoints(data)
  const out: IncidentMarker[] = []
  for (const r of data.snapshot.incident_refs) {
    const id = r.alert_id
    const ruleId = r.rule_id ?? ''
    if (!id) continue
    const c = zoneCentroid(data.scene, r.zone)
    let pos: [number, number] | null = c
    let where: IncidentMarker['where'] = 'zone'
    if (!c && !r.zone && eventTimes[id]) {
      const t = Date.parse(eventTimes[id])
      const p = pts.filter((q) => Date.parse(q.at) <= t).at(-1)
      if (p) {
        pos = [p.e, p.n]
        where = 'drone'
      }
    }
    if (!pos) continue // unknown zone and no drone position: listed elsewhere, no marker
    out.push({
      id,
      ruleId,
      severity: r.severity ?? 'HIGH',
      e: pos[0],
      n: pos[1],
      where,
      label: `${ruleLabel(ruleId)}: ${where === 'zone' ? 'approximate zone location' : 'drone position at alert'}`,
    })
  }
  const groups = new Map<string, IncidentMarker[]>()
  for (const m of out) {
    const k = `${Math.round(m.e)},${Math.round(m.n)}`
    groups.set(k, [...(groups.get(k) ?? []), m])
  }
  for (const g of groups.values()) g.forEach((m, i) => (m.e += (i - (g.length - 1) / 2) * SPREAD_M))
  return out
}
