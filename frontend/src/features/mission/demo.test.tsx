import { QueryClient } from '@tanstack/react-query'
import { afterEach, vi } from 'vitest'
import { useUi } from '../../stores/ui'
import { alert, snapshot, stubFetch } from '../../test/helpers'
import { runDemo, runTruckVisits } from './demo'
import { missionKey } from './replay'

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

test('Run demo replays the whole D9 mission frame by frame, then opens the earliest alert', async () => {
  const d9 = (o: Parameters<typeof snapshot>[0]) => {
    const s = snapshot(o)
    return { ...s, mission: { ...s.mission, scenario_id: 'D9' } }
  }
  const s0 = d9({ revision: 0 })
  let rev = 0
  const fetch = stubFetch([
    ['POST', /replay\/step$/, () => {
      rev += 1
      // Alerts appear from the first step; the replay is done on the third.
      return { snapshot: { ...d9({ revision: rev, done: rev >= 3 }), alerts_total: 2 }, frames_processed: 1 }
    }],
    ['GET', /\/alerts$/, () => ({
      items: [alert({ alert_id: 'AL-LATE', event_time: '2026-12-07T00:05:00+05:30' }), alert({ alert_id: 'AL-FIRST', event_time: '2026-12-07T00:02:40+05:30' })],
      total: 2, limit: 100, offset: 0,
    })],
  ])
  const qc = new QueryClient()
  qc.setQueryData(missionKey('M1'), s0)
  useUi.setState({ drawer: null, epoch: 0, speed: 4 })
  await runDemo(qc, s0)
  const steps = fetch.mock.calls.filter((c) => String(c[0]).endsWith('/replay/step'))
  expect(steps).toHaveLength(3) // keeps going after the first alert, stops when the replay is done
  expect(steps.map((c) => JSON.parse(String(c[1]?.body)).expected_revision)).toEqual([0, 1, 2])
  expect(steps.map((c) => JSON.parse(String(c[1]?.body)).frames)).toEqual([1, 1, 1]) // one frame per step, like Play
  expect(fetch.mock.calls.some((c) => c[1]?.method === 'POST' && String(c[0]).endsWith('/missions'))).toBe(false) // reused D9
  expect(useUi.getState().drawer).toEqual({ kind: 'alert', id: 'AL-FIRST' })
})

test('Truck visits plays D2 at the Play pace (800 ms / speed per frame), then opens Search', async () => {
  const d2 = (o: Parameters<typeof snapshot>[0]) => {
    const s = snapshot(o)
    return { ...s, mission: { ...s.mission, scenario_id: 'D2' } }
  }
  const s0 = d2({ revision: 0 })
  let rev = 0
  const at: number[] = []
  stubFetch([
    ['POST', /replay\/step$/, () => {
      at.push(performance.now())
      rev += 1
      return { snapshot: d2({ revision: rev, done: rev >= 3 }), frames_processed: 1 }
    }],
  ])
  const qc = new QueryClient()
  qc.setQueryData(missionKey('M1'), s0)
  useUi.setState({ drawer: null, epoch: 0, speed: 4 })
  await runTruckVisits(qc, s0)
  expect(at).toHaveLength(3)
  // 800 / 4 = 200 ms between frames (small margin for timer jitter); the old batch run had no pause.
  expect(at[1] - at[0]).toBeGreaterThanOrEqual(180)
  expect(at[2] - at[1]).toBeGreaterThanOrEqual(180)
  expect(window.location.pathname).toBe('/frames')
})
