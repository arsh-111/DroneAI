import { alert } from '../test/helpers'
import { alertsSentence, rationaleNumbers, whySentence } from './alertText'

const tz = 'Asia/Kolkata'

test('numbers come only from the rationale text', () => {
  expect(rationaleNumbers('Same associated person observed at main_gate for 100 s (threshold 90 s) during restricted hours')).toEqual({
    observedS: 100, thresholdS: 90, batteryPct: undefined, batteryLimitPct: undefined,
  })
  expect(rationaleNumbers('No valid fresh telemetry for 75 s of event time (> 60 s); clears on the next fresh sample.')).toMatchObject({ observedS: 75, thresholdS: 60 })
  expect(rationaleNumbers('Battery 14% <= 15% (battery incident 1); closes when battery > 20%.')).toMatchObject({ batteryPct: 14, batteryLimitPct: 15 })
  expect(rationaleNumbers('Explicit non-negated smoke observation.')).toEqual({})
})

test('why sentence: rule, zone, time, rationale numbers and evidence span', () => {
  const a = alert({
    evidence: [
      { kind: 'frame', ref: 'F2', at: '2026-12-07T00:02:40+05:30', summary: 'b' },
      { kind: 'frame', ref: 'F1', at: '2026-12-07T00:01:00+05:30', summary: 'a' },
    ],
  })
  expect(whySentence(a, tz)).toBe(
    "Potential nighttime loitering at Main gate, 00:02:40. Observed for 100 s; the rule's threshold is 90 s. Based on 2 evidence frames from 00:01:00 to 00:02:40.",
  )
})

test('why sentence leaves out what the data does not contain', () => {
  const a = alert({ rule_id: 'fire_smoke', zone: null, rationale: 'Explicit non-negated smoke observation.', evidence: [] })
  expect(whySentence(a, tz)).toBe('Possible fire/smoke at an unknown zone, 00:02:40.')
})

test('patrol sentence from alert records', () => {
  expect(alertsSentence([], tz)).toBeNull()
  expect(alertsSentence([alert(), alert({ alert_id: 'A2', status: 'resolved', rule_id: 'battery_low', zone: 'dock', event_time: '2026-12-07T00:05:00+05:30' })], tz)).toBe(
    '2 alerts so far (1 open). Most recent: Low battery at Dock, 00:05:00.',
  )
})
