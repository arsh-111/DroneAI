import { render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import App from './App'

afterEach(() => vi.unstubAllGlobals())

test('shows connected API status from /api/health', async () => {
  const fetchMock = vi.fn().mockResolvedValue(
    new Response(JSON.stringify({ status: 'ok', version: '0.0.1' }), { status: 200 }),
  )
  vi.stubGlobal('fetch', fetchMock)
  render(<App />)
  expect(screen.getByText('SIMULATION / REPLAY')).toBeInTheDocument()
  expect(await screen.findByText('API: connected (v0.0.1)')).toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledWith('/api/health', expect.anything())
})

test('shows unreachable when the API fails', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network')))
  render(<App />)
  expect(await screen.findByText('API: unreachable')).toBeInTheDocument()
})
