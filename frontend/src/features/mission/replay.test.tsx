import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import type { MissionSnapshot } from '../../lib/api/client'
import { useUi } from '../../stores/ui'
import { HttpError, snapshot, stubFetch } from '../../test/helpers'
import { missionKey, resetMission, stepMission, useSnapshot } from './replay'

let qc: QueryClient
beforeEach(() => {
  qc = new QueryClient()
  qc.setQueryData(missionKey('M1'), snapshot({ revision: 3 }))
  useUi.setState({ epoch: 0, stepping: false, playing: false })
})
afterEach(() => vi.unstubAllGlobals())

const snap = () => qc.getQueryData<MissionSnapshot>(missionKey('M1'))

test('a step sends the expected revision and adopts the returned snapshot', async () => {
  const fetch = stubFetch([['POST', /replay\/step$/, () => ({ request_id: 'a', action: 'step', step: null, snapshot: snapshot({ revision: 4 }) })]])
  await stepMission(qc, 'M1', 5)
  expect(JSON.parse(String(fetch.mock.calls[0][1]?.body))).toMatchObject({ expected_revision: 3, frames: 5 })
  expect(snap()?.mission.revision).toBe(4)
  expect(useUi.getState().stepping).toBe(false)
})

test('steps never overlap: a second call while one is in flight is a no-op', async () => {
  let release: (v: unknown) => void = () => undefined
  const fetch = stubFetch([['POST', /replay\/step$/, () => new Promise((r) => (release = r))]])
  const first = stepMission(qc, 'M1', 1)
  expect(await stepMission(qc, 'M1', 1)).toBeNull()
  release({ request_id: 'a', action: 'step', step: null, snapshot: snapshot({ revision: 4 }) })
  await first
  expect(fetch).toHaveBeenCalledTimes(1)
})

test('a step response that arrives after a reset (new epoch) is dropped', async () => {
  let release: (v: unknown) => void = () => undefined
  stubFetch([['POST', /replay\/step$/, () => new Promise((r) => (release = r))]])
  const pending = stepMission(qc, 'M1', 1)
  useUi.getState().newEpoch() // reset / mission change happened meanwhile
  qc.setQueryData(missionKey('M1'), snapshot({ revision: 9 })) // post-reset state
  release({ request_id: 'a', action: 'step', step: null, snapshot: snapshot({ revision: 4 }) })
  expect(await pending).toBeNull()
  expect(snap()?.mission.revision).toBe(9)
})

test('409 stale revision adopts the server snapshot and surfaces the error', async () => {
  stubFetch([
    ['POST', /replay\/step$/, () => {
      throw new HttpError(409, { error: { code: 'stale_revision', message: 'stale', request_id: 'x' }, snapshot: snapshot({ revision: 7 }) })
    }],
  ])
  await expect(stepMission(qc, 'M1', 1)).rejects.toMatchObject({ code: 'stale_revision' })
  expect(snap()?.mission.revision).toBe(7)
})

test('reset stops play, uses the current server revision and replaces cached mission data', async () => {
  useUi.setState({ playing: true, viewIndex: 4 })
  qc.setQueryData([...missionKey('M1'), 'alerts', {}], { items: ['old'] })
  const fetch = stubFetch([
    ['GET', /missions\/M1$/, () => snapshot({ revision: 5 })],
    ['POST', /replay\/reset$/, () => ({ request_id: 'b', action: 'reset', step: null, snapshot: snapshot({ revision: 6 }) })],
  ])
  await resetMission(qc, 'M1')
  const resetCall = fetch.mock.calls.find((c) => String(c[0]).endsWith('/reset'))
  expect(JSON.parse(String(resetCall?.[1]?.body)).expected_revision).toBe(5)
  expect(useUi.getState()).toMatchObject({ playing: false, viewIndex: null })
  expect(qc.getQueryData([...missionKey('M1'), 'alerts', {}])).toBeUndefined()
  expect(snap()?.mission.revision).toBe(6)
})

test('a mounted view shows the post-reset snapshot (regression: removeQueries detached observers)', async () => {
  function Rev() {
    const s = useSnapshot('M1')
    return <span>rev {s.data?.mission.revision}</span>
  }
  stubFetch([
    ['GET', /missions\/M1$/, () => snapshot({ revision: 5 })],
    ['POST', /replay\/reset$/, () => ({ request_id: 'b', action: 'reset', step: null, snapshot: snapshot({ revision: 6 }) })],
  ])
  render(
    <QueryClientProvider client={qc}>
      <Rev />
    </QueryClientProvider>,
  )
  expect(screen.getByText('rev 3')).toBeInTheDocument()
  await act(() => resetMission(qc, 'M1'))
  expect(await screen.findByText('rev 6')).toBeInTheDocument()
})
