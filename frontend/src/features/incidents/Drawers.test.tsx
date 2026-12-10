import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { useUi } from '../../stores/ui'
import { alert, renderWithMission, stubFetch } from '../../test/helpers'
import { DrawerHost } from './Drawers'

afterEach(() => vi.unstubAllGlobals())

test('alert drawer shows rule, rationale, evidence; opening evidence does not touch replay', async () => {
  stubFetch([
    ['GET', /alerts\/AL-1$/, () => ({ alert: alert(), dispatches: [{ status: 'delivered', error: null }] })],
    ['GET', /frames\/D3-1207-000100$/, () => ({
      frame: { mission_id: 'M1', frame_id: 'D3-1207-000100', captured_at: '2026-12-07T00:01:00+05:30', raw_description: 'A person at the gate', status: 'accepted', telemetry: null },
      observations: [], image_url: '/x.png', image_label: 'SIMULATED - NOT CAMERA FOOTAGE',
    })],
  ])
  useUi.setState({ drawer: { kind: 'alert', id: 'AL-1' }, viewIndex: null, playing: false, epoch: 3 })
  renderWithMission(<DrawerHost />)
  expect(await screen.findByText('Potential nighttime loitering')).toBeInTheDocument()
  expect(screen.getByText(/threshold 90 s/)).toBeInTheDocument() // the rule's own record
  // Why it fired, from alert fields only; the span caption from evidence times only.
  expect(screen.getByText(
    "Fired at Main gate at 00:02:40. Observed for 100 s; the rule's threshold is 90 s. Based on 1 evidence frame at 00:01:00.",
  )).toBeInTheDocument()
  expect(screen.getByText('One evidence record, at 00:01:00.')).toBeInTheDocument()
  // Codes stay behind the technical-details disclosure.
  expect(screen.getByText('Technical details').closest('details')).not.toHaveAttribute('open')
  expect(screen.getByText('night_loitering').closest('details')).not.toBeNull()
  expect(screen.getByRole('button', { name: /^Open frame D3-1207-000100 at 00:01:00/ })).toBeInTheDocument()
  await act(async () => fireEvent.click(screen.getByRole('button', { name: /^Open frame/ })))
  expect(await screen.findByText('A person at the gate', { selector: 'dd' })).toBeInTheDocument()
  expect(screen.getByText(/missing or stale for this frame \(never shown as zero\)/)).toBeInTheDocument()
  expect(useUi.getState()).toMatchObject({ viewIndex: null, playing: false, epoch: 3 })
})
