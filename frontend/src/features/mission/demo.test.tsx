import { QueryClient } from '@tanstack/react-query'
import { afterEach, vi } from 'vitest'
import { useUi } from '../../stores/ui'
import { alert, snapshot, stubFetch } from '../../test/helpers'
import { runDemo } from './demo'
import { missionKey } from './replay'

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

test('Run demo steps the D3 mission until the first alert exists, then opens the earliest alert', async () => {
  const s0 = snapshot({ revision: 0 })
  let rev = 0
  const fetch = stubFetch([
    ['POST', /replay\/step$/, () => {
      rev += 1
      // The first alert appears on the third step.
      return { snapshot: { ...snapshot({ revision: rev }), alerts_total: rev >= 3 ? 2 : 0 }, frames_processed: 5 }
    }],
    ['GET', /\/alerts$/, () => ({
      items: [alert({ alert_id: 'AL-LATE', event_time: '2026-12-07T00:05:00+05:30' }), alert({ alert_id: 'AL-FIRST', event_time: '2026-12-07T00:02:40+05:30' })],
      total: 2, limit: 100, offset: 0,
    })],
  ])
  const qc = new QueryClient()
  qc.setQueryData(missionKey('M1'), s0)
  useUi.setState({ drawer: null, epoch: 0 })
  await runDemo(qc, s0)
  const steps = fetch.mock.calls.filter((c) => String(c[0]).endsWith('/replay/step'))
  expect(steps).toHaveLength(3) // stops at the first snapshot with an alert, not at the end
  expect(steps.map((c) => JSON.parse(String(c[1]?.body)).expected_revision)).toEqual([0, 1, 2])
  expect(fetch.mock.calls.some((c) => c[1]?.method === 'POST' && String(c[0]).endsWith('/missions'))).toBe(false) // reused D3
  expect(useUi.getState().drawer).toEqual({ kind: 'alert', id: 'AL-FIRST' })
})
