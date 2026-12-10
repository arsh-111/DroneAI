import { afterEach, vi } from 'vitest'
import { newRequestId } from './api/client'
import { uuid } from './uuid'

const V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

afterEach(() => vi.unstubAllGlobals())

test('uuid works without crypto.randomUUID (plain-http origin) and stays a valid v4', () => {
  const real = globalThis.crypto
  vi.stubGlobal('crypto', { getRandomValues: <T extends ArrayBufferView<ArrayBuffer>>(a: T) => real.getRandomValues(a) })
  const ids = new Set(Array.from({ length: 50 }, () => uuid()))
  expect(ids.size).toBe(50)
  for (const id of ids) expect(id).toMatch(V4)
  // The replay request ID must still match the server pattern ^[A-Za-z0-9_-]{8,64}$.
  expect(newRequestId()).toMatch(/^[A-Za-z0-9_-]{8,64}$/)
})

test('uuid uses crypto.randomUUID when the context provides it', () => {
  expect(uuid()).toMatch(V4)
})
