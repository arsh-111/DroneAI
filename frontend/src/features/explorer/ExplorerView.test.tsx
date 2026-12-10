import { screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { useUi } from '../../stores/ui'
import { renderWithMission, stubFetch } from '../../test/helpers'
import { ExplorerView } from './ExplorerView'

afterEach(() => vi.unstubAllGlobals())

const frame = {
  mission_id: 'M1', frame_id: 'D2-1206-140200', captured_at: '2026-12-06T14:02:00+05:30',
  raw_description: 'Blue Ford F150 truck enters the garage', status: 'accepted', telemetry: null,
}

test('the Truck visits preset filters by object once, and rows lead with the time', async () => {
  const fetch = stubFetch([['GET', /\/frames$/, () => ({ items: [frame], total: 1, limit: 25, offset: 0 })]])
  useUi.setState({ searchPreset: { object: 'truck' } })
  renderWithMission(<ExplorerView />)
  const open = await screen.findByRole('button', { name: 'Open frame D2-1206-140200 at 14:02:00' })
  expect(open).toHaveTextContent('14:02:00')
  const urls = fetch.mock.calls.map((c) => String(c[0]))
  expect(urls.some((u) => u.includes('object_type=truck'))).toBe(true)
  expect(screen.getByText('Object: Truck')).toBeInTheDocument()
  expect(useUi.getState().searchPreset).toBeNull() // consumed
})
