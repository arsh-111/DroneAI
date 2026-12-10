import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { snapshot, stubFetch } from '../test/helpers'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

// Both tests render the whole app; under check.sh's parallel load the first render took 5.3 s once
// (0.35 s alone), so they get a longer timeout. Assertions are unchanged.
const APP_TIMEOUT = 15_000

const health = { status: 'ok', version: '0.0.1', reasoning_mode: 'deterministic', reasoning_provider: null, reasoning_reason: 'llm_disabled' }

test('an unknown mission link creates a fresh D3 mission, says so, and keeps the deep link view', async () => {
  window.history.replaceState(null, '', '/incidents?m=FOREIGN')
  const fetch = stubFetch([
    ['GET', /^\/api\/health$/, () => health],
    ['GET', /^\/api\/v1\/scenarios$/, () => ({ scenarios: [] })],
    ['POST', /^\/api\/v1\/missions$/, () => snapshot({ id: 'NEW' })],
    ['GET', /missions\/NEW$/, () => snapshot({ id: 'NEW' })],
    ['GET', /missions\/NEW\/alerts$/, () => ({ items: [], total: 0, limit: 100, offset: 0 })],
  ])
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  )
  expect(await screen.findByText(/was not found for this session; a new default mission was created/)).toBeInTheDocument()
  expect(window.location.pathname + window.location.search).toBe('/incidents?m=NEW')
  const create = fetch.mock.calls.find((c) => c[1]?.method === 'POST')
  expect(JSON.parse(String(create?.[1]?.body))).toEqual({ scenario_id: 'D3' })
  expect(screen.getByText('Simulated replay')).toBeInTheDocument()
  expect(await screen.findByText('Rule-based answers (AI off)')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /Incidents/ })).toHaveAttribute('aria-current', 'page')
}, APP_TIMEOUT)

test('fresh mission: skip link is the first tab stop, navigation has text labels, welcome offers Run demo', async () => {
  stubFetch([
    ['GET', /^\/api\/health$/, () => health],
    ['GET', /^\/api\/v1\/scenarios$/, () => ({ scenarios: [] })],
    ['POST', /^\/api\/v1\/missions$/, () => snapshot({ id: 'NEW' })],
    ['GET', /missions\/NEW$/, () => snapshot({ id: 'NEW' })],
    ['GET', /missions\/NEW\/alerts$/, () => ({ items: [], total: 0, limit: 100, offset: 0 })],
  ])
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <App />
    </QueryClientProvider>,
  )
  expect(await screen.findByRole('button', { name: 'Run demo' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Truck visits (D2)' })).toBeInTheDocument()
  const tabbable = document.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), select, input, [tabindex="0"]')
  expect(tabbable[0]).toHaveTextContent('Skip to content')
  expect(tabbable[0]).toHaveAttribute('href', '#main')
  expect(document.getElementById('main')).not.toBeNull()
  for (const name of ['Overview', 'Incidents', 'Search', 'Analyst']) expect(screen.getByRole('link', { name })).toBeVisible()
}, APP_TIMEOUT)

test('slow first load: after 3 s the page says the server is waking up', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    stubFetch([
      ['GET', /^\/api\/health$/, () => health],
      ['POST', /^\/api\/v1\/missions$/, () => new Promise(() => undefined)], // server still waking
    ])
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <App />
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Preparing a simulated patrol for you…')).toBeInTheDocument()
    await act(async () => vi.advanceTimersByTime(3100))
    expect(screen.getByText(/The server is waking up/)).toBeInTheDocument()
  } finally {
    vi.useRealTimers()
  }
}, APP_TIMEOUT)
