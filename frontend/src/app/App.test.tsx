import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { snapshot, stubFetch } from '../test/helpers'
import App from './App'

afterEach(() => {
  vi.unstubAllGlobals()
  window.history.replaceState(null, '', '/')
})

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
  expect(screen.getByText('SIMULATION / REPLAY')).toBeInTheDocument()
  expect(await screen.findByText('Deterministic (no LLM): llm_disabled')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: /Incidents/ })).toHaveAttribute('aria-current', 'page')
})
