import { act, fireEvent, screen } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import { useUi } from '../../stores/ui'
import { HttpError, answer, renderWithMission, stubFetch } from '../../test/helpers'
import { AnalystView } from './AnalystView'
import { useAnalystLog } from './log'

beforeEach(() => {
  useAnalystLog.setState({ turns: {} })
  useUi.setState({ drawer: null, epoch: 0 })
})
afterEach(() => vi.unstubAllGlobals())

function ask(q: string) {
  fireEvent.change(screen.getByLabelText('Question for the analyst'), { target: { value: q } })
  fireEvent.click(screen.getByRole('button', { name: /Ask/ }))
}

test('pending state, honest fallback label, citation opens the real frame', async () => {
  let release: (v: unknown) => void = () => undefined
  stubFetch([['POST', /analyst\/query$/, () => new Promise((r) => (release = r))]])
  renderWithMission(<AnalystView />)
  ask('How many visits?')
  expect(await screen.findByText('Analyzing mission evidence…')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /Ask/ })).toBeDisabled() // no duplicate submit
  await act(async () => release(answer()))
  expect(await screen.findByText('Deterministic (no LLM): llm_disabled')).toBeInTheDocument()
  expect(screen.queryByText('Analyzing mission evidence…')).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: /frame: D2-1206-115900/ }))
  expect(useUi.getState().drawer).toEqual({ kind: 'frame', id: 'D2-1206-115900' })
})

test('LLM answer is labelled with the provider name only', async () => {
  stubFetch([['POST', /analyst\/query$/, () => answer({ mode: 'llm', provider: 'groq', fallback_reason: null, rounds: 2 })]])
  renderWithMission(<AnalystView />)
  ask('How many visits?')
  expect(await screen.findByText('AI: Groq')).toBeInTheDocument()
})

test('errors keep history and offer retry', async () => {
  let fail = true
  stubFetch([
    ['POST', /analyst\/query$/, () => {
      if (fail) throw new HttpError(409, { error: { code: 'busy', message: 'An analyst request is already in progress', request_id: 'x' } })
      return answer()
    }],
  ])
  renderWithMission(<AnalystView />)
  ask('Why the alert?')
  expect(await screen.findByRole('alert')).toHaveTextContent('already in progress')
  fail = false
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
  expect(await screen.findByText('2 observed entry episodes.')).toBeInTheDocument()
  expect(screen.getAllByText('Why the alert?')).toHaveLength(2) // original question kept, retried once
})

test('cancel stops waiting and suppresses the late answer', async () => {
  stubFetch([['POST', /analyst\/query$/, () => new Promise(() => undefined)]])
  renderWithMission(<AnalystView />)
  ask('Slow question')
  fireEvent.click(await screen.findByRole('button', { name: /Cancel/ }))
  expect(screen.queryByText('Analyzing mission evidence…')).not.toBeInTheDocument()
  expect(screen.getByRole('alert')).toHaveTextContent('Cancelled')
})
