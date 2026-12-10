import { ApiError } from './api/client'
import { describeError } from './errors'

const err = (status: number, code: string, message: string) => new ApiError(status, { error: { code, message, request_id: 'req123' } }, '', null)

test('errors say what happened and what to do; codes stay in the detail', () => {
  const stale = describeError(err(409, 'stale_revision', 'Mission revision changed; current snapshot attached'))
  expect(stale.message).toMatch(/latest state is now shown/)
  expect(stale.message).not.toMatch(/stale_revision|revision/)
  expect(stale.detail).toBe('HTTP 409 · stale_revision · request req123 · Mission revision changed; current snapshot attached')
  expect(describeError(err(409, 'conflict', 'Mission limit for this session reached')).message).toMatch(/mission limit/)
  expect(describeError(err(409, 'conflict', 'A replay request for this mission is already in progress')).message).toMatch(/still running/)
  expect(describeError(err(503, 'unavailable', 'Demo is at session capacity; try again later')).message).toMatch(/capacity/)
  expect(describeError(err(500, 'internal_error', 'Internal server error')).message).toMatch(/Try again/)
  expect(describeError(new TypeError('Failed to fetch')).message).toMatch(/Could not reach the server/)
})
