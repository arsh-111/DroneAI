// Spend cap and fallback behaviour of the patrol summary. Every request is a local stub: no
// provider and no billed call is reachable from these tests.
import { screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { alert, renderWithMission, snapshot, stubFetch } from '../../test/helpers'
import { PatrolSummary } from './PatrolSummary'

afterEach(() => vi.unstubAllGlobals())

const llmHealth = { status: 'ok', version: '0.0.1', reasoning_mode: 'llm', reasoning_provider: 'groq', reasoning_reason: null }
const offHealth = { ...llmHealth, reasoning_mode: 'deterministic', reasoning_provider: null, reasoning_reason: 'llm_disabled' }
const alerts = () => ({ items: [alert()], total: 1, limit: 100, offset: 0 })
const withAlert = () => ({ ...snapshot({ revision: 4 }), alerts_total: 1, alerts_open: 1 })
const summary = (over: object) => ({
  sentence: 'AI sentence.', mode: 'llm', provider: 'groq', fallback_reason: null, evidence: [], mission_revision: 4, cached: false, ...over,
})

test('spend cap reached: says so plainly and shows the sentence built from alert records', async () => {
  const fetch = stubFetch([
    ['GET', /^\/api\/health$/, () => llmHealth],
    ['GET', /\/alerts$/, alerts],
    ['GET', /\/summary$/, () => summary({ sentence: 'Deterministic server sentence.', mode: 'deterministic', provider: null, fallback_reason: 'spend_cap' })],
  ])
  renderWithMission(<PatrolSummary />, withAlert())
  expect(await screen.findByText(/AI budget for this demo is used up/)).toBeInTheDocument()
  expect(screen.getByText('Rule-based answers (AI budget used up)')).toBeInTheDocument()
  expect(await screen.findByText('1 alert so far (1 open). Most recent: Potential nighttime loitering at Main gate, 00:02:40.')).toBeInTheDocument()
  expect(fetch.mock.calls.filter((c) => String(c[0]).endsWith('/summary'))).toHaveLength(1) // fetched once
})

test('AI mode: the stored summary sentence is shown with its mode', async () => {
  stubFetch([
    ['GET', /^\/api\/health$/, () => llmHealth],
    ['GET', /\/alerts$/, alerts],
    ['GET', /\/summary$/, () => summary({})],
  ])
  renderWithMission(<PatrolSummary />, withAlert())
  expect(await screen.findByText('AI sentence.')).toBeInTheDocument()
  expect(screen.getByText('AI analyst (Groq)')).toBeInTheDocument()
})

test('rule-based mode never calls the summary endpoint', async () => {
  const fetch = stubFetch([
    ['GET', /^\/api\/health$/, () => offHealth],
    ['GET', /\/alerts$/, alerts],
  ])
  renderWithMission(<PatrolSummary />, withAlert())
  expect(await screen.findByText(/^1 alert so far/)).toBeInTheDocument()
  expect(screen.getByText('Built from alert records')).toBeInTheDocument()
  expect(fetch.mock.calls.some((c) => String(c[0]).includes('/summary'))).toBe(false)
})

test('AI mode before any alert: no summary request yet', async () => {
  const fetch = stubFetch([
    ['GET', /^\/api\/health$/, () => llmHealth],
    ['GET', /\/alerts$/, () => ({ items: [], total: 0, limit: 100, offset: 0 })],
  ])
  renderWithMission(<PatrolSummary />)
  expect(await screen.findByText('No rule has fired in the frames replayed so far.')).toBeInTheDocument()
  expect(fetch.mock.calls.some((c) => String(c[0]).includes('/summary'))).toBe(false)
})
