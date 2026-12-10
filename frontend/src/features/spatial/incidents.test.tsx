import { render } from '@testing-library/react'
import type { SpatialResponse } from '../../lib/api/client'
import { RULE_LABEL } from '../../lib/format'
import { spatial } from '../../test/helpers'
import { SvgProperty } from './SvgProperty'
import { RULE_ICON, incidentMarkers } from './incidents'

const T = (hms: string) => `2026-12-10T${hms}+05:30`
// Two accepted samples: at the anchor (0, 0) at 00:20, then ~11 m north at 00:23.
const tel = (at: string, lat: number) => ({ observed_at: at, lat, lon: -20, altitude_m: 35 })

function data(refs: Record<string, string | null>[]): SpatialResponse {
  const d = spatial()
  return {
    ...d,
    snapshot: { ...d.snapshot, trail: [tel(T('00:20:00'), -30), tel(T('00:23:00'), -29.9999)], incident_refs: refs },
  } as unknown as SpatialResponse
}

test('every rule in the incident filter has its own map icon', () => {
  expect(Object.keys(RULE_ICON).sort()).toEqual(Object.keys(RULE_LABEL).sort())
  expect(new Set(Object.values(RULE_ICON)).size).toBe(Object.keys(RULE_ICON).length)
})

test('zone alerts sit at the zone centroid; health alerts at the drone position at alert time', () => {
  const m = incidentMarkers(
    data([
      { alert_id: 'A-ZONE', rule_id: 'night_loitering', severity: 'HIGH', zone: 'main_gate' },
      { alert_id: 'A-BAT', rule_id: 'battery_low', severity: 'HIGH', zone: null },
      { alert_id: 'A-EARLY', rule_id: 'battery_critical', severity: 'CRITICAL', zone: null },
      { alert_id: 'A-NOTIME', rule_id: 'telemetry_interruption', severity: 'MEDIUM', zone: null },
      { alert_id: 'A-UNKNOWN', rule_id: 'fire_smoke', severity: 'CRITICAL', zone: 'nowhere' },
    ]),
    { 'A-BAT': T('00:21:00'), 'A-EARLY': T('00:10:00') },
  )
  const byId = Object.fromEntries(m.map((x) => [x.id, x]))
  expect(byId['A-ZONE']).toMatchObject({ where: 'zone', e: 5, n: 5, label: 'Potential nighttime loitering: approximate zone location' })
  // 00:21 is after the 00:20 sample and before the 00:23 one: the 00:20 position, not a later one.
  expect(byId['A-BAT']).toMatchObject({ where: 'drone', label: 'Low battery: drone position at alert' })
  expect(Math.abs(byId['A-BAT'].e) + Math.abs(byId['A-BAT'].n)).toBeLessThan(0.01)
  expect(byId['A-EARLY']).toBeUndefined() // no accepted position before the alert
  expect(byId['A-NOTIME']).toBeUndefined() // alert time not loaded yet
  expect(byId['A-UNKNOWN']).toBeUndefined() // zone without geometry: listed, never guessed
})

test('markers sharing a zone are spread apart so each stays clickable', () => {
  const m = incidentMarkers(
    data([
      { alert_id: 'A1', rule_id: 'night_loitering', severity: 'HIGH', zone: 'main_gate' },
      { alert_id: 'A2', rule_id: 'repeat_vehicle_visit', severity: 'INFO', zone: 'main_gate' },
    ]),
    {},
  )
  expect(m.map((x) => x.n)).toEqual([5, 5])
  expect(m[0].e).toBeLessThan(m[1].e)
  expect((m[0].e + m[1].e) / 2).toBeCloseTo(5)
})

test('the 2D schematic draws one marker per rule with its label', () => {
  const d = data([
    { alert_id: 'A1', rule_id: 'night_loitering', severity: 'HIGH', zone: 'main_gate' },
    { alert_id: 'A2', rule_id: 'battery_low', severity: 'HIGH', zone: null },
  ])
  const { container, getByRole } = render(<SvgProperty data={d} tz="Asia/Kolkata" markers={incidentMarkers(d, { A2: T('00:21:00') })} />)
  expect([...container.querySelectorAll('g[data-rule]')].map((g) => g.getAttribute('data-rule'))).toEqual(['night_loitering', 'battery_low'])
  expect(getByRole('button', { name: 'Low battery: drone position at alert' })).toBeInTheDocument()
})
