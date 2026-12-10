import { localToIso, modeLabel } from './format'

test('mode label contract (D-025, plain words)', () => {
  expect(modeLabel('llm', 'groq', null)).toBe('AI analyst (Groq)')
  expect(modeLabel('deterministic', null, 'llm_disabled')).toBe('Rule-based answers (AI off)')
  expect(modeLabel('deterministic', null, 'spend_cap')).toBe('Rule-based answers (AI budget used up)')
  expect(modeLabel('deterministic', null, 'rate_limited')).toBe('Rule-based answer (AI unavailable: the provider is rate limiting)')
  // A fallback is never labelled AI, even if a provider is named; reason codes never reach the screen.
  const fb = modeLabel('deterministic', 'groq', 'provider_error')
  expect(fb).toBe('Rule-based answer (AI unavailable: the provider returned an error)')
  expect(fb).not.toMatch(/provider_error|AI analyst/)
})

test('local HH:MM resolves on the mission day, rolling past midnight', () => {
  const start = '2026-12-06T23:50:00+05:30'
  expect(localToIso('23:55', start)).toBe('2026-12-06T23:55:00+05:30')
  expect(localToIso('00:01', start)).toBe('2026-12-07T00:01:00+05:30')
  expect(localToIso('24:00', start)).toBeUndefined()
  expect(localToIso('9:00', start)).toBeUndefined()
})
