// HIGH and CRITICAL share one red: they must differ without colour, by shape and by word,
// both in the alert row and in the alert detail header.
import { screen, within } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { DrawerHost } from '../../features/incidents/Drawers'
import { IncidentsView } from '../../features/incidents/IncidentsView'
import { useUi } from '../../stores/ui'
import { alert, renderWithMission, stubFetch } from '../../test/helpers'

afterEach(() => vi.unstubAllGlobals())

const high = alert({ alert_id: 'AL-H', severity: 'HIGH' })
const critical = alert({ alert_id: 'AL-C', severity: 'CRITICAL', rule_id: 'fire_smoke' })

const badge = (el: HTMLElement) => el.querySelector('[data-shape]') as HTMLElement

test('alert rows: HIGH is a triangle and the word High, CRITICAL an octagon and the word Critical', async () => {
  stubFetch([['GET', /\/alerts$/, () => ({ items: [high, critical], total: 2, limit: 100, offset: 0 })]])
  renderWithMission(<IncidentsView />)
  const highRow = (await screen.findByRole('button', { name: 'Potential nighttime loitering' })).closest('tr') as HTMLElement
  const critRow = screen.getByRole('button', { name: 'Possible fire/smoke' }).closest('tr') as HTMLElement
  expect(badge(highRow)).toHaveAttribute('data-shape', 'triangle')
  expect(within(badge(highRow)).getByText('High')).toBeInTheDocument()
  expect(badge(critRow)).toHaveAttribute('data-shape', 'octagon')
  expect(within(badge(critRow)).getByText('Critical')).toBeInTheDocument()
  // Different icon geometry, not only a different class: the SVG paths differ.
  expect(badge(highRow).querySelector('svg')?.innerHTML).not.toBe(badge(critRow).querySelector('svg')?.innerHTML)
})

test.each([
  [high, 'triangle', 'High'],
  [critical, 'octagon', 'Critical'],
])('alert detail header shows the shape and word for %#', async (a, shape, word) => {
  stubFetch([['GET', new RegExp(`alerts/${a.alert_id}$`), () => ({ alert: a, dispatches: [] })]])
  useUi.setState({ drawer: { kind: 'alert', id: a.alert_id } })
  renderWithMission(<DrawerHost />)
  const dialog = await screen.findByRole('dialog')
  const b = await within(dialog).findByText(word)
  expect(b.closest('[data-shape]')).toHaveAttribute('data-shape', shape)
})
