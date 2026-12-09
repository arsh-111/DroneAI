import { localToIso, modeLabel } from './format'

test('mode label contract (D-025)', () => {
  expect(modeLabel('llm', 'groq', null)).toBe('AI: Groq')
  expect(modeLabel('deterministic', null, 'rate_limited')).toBe('Deterministic (no LLM): rate_limited')
  // A fallback is never labelled AI, even if a provider is named.
  expect(modeLabel('deterministic', 'groq', 'provider_error')).toBe('Deterministic (no LLM): provider_error')
})

test('local HH:MM resolves on the mission day, rolling past midnight', () => {
  const start = '2026-12-06T23:50:00+05:30'
  expect(localToIso('23:55', start)).toBe('2026-12-06T23:55:00+05:30')
  expect(localToIso('00:01', start)).toBe('2026-12-07T00:01:00+05:30')
  expect(localToIso('24:00', start)).toBeUndefined()
  expect(localToIso('9:00', start)).toBeUndefined()
})
