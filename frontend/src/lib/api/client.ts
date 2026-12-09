// Single typed fetch client. Relative URLs only: same origin in prod, Vite proxy in dev.

export interface Health {
  status: string
  version: string
}

export interface ApiErrorBody {
  error: { code: string; message: string; request_id: string }
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null

  constructor(status: number, code: string, message: string, requestId: string | null) {
    super(message)
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(path, { signal, headers: { Accept: 'application/json' } })
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as ApiErrorBody | null
    throw new ApiError(
      res.status,
      body?.error.code ?? 'http_error',
      body?.error.message ?? res.statusText,
      body?.error.request_id ?? res.headers.get('X-Request-ID'),
    )
  }
  return (await res.json()) as T
}

export const getHealth = (signal?: AbortSignal) => apiGet<Health>('/api/health', signal)
