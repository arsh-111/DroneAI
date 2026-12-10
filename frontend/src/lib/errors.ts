// Errors in operator words: what happened and what to do. The technical detail (status, code,
// request ID, server message) stays available behind a disclosure.
import { ApiError } from './api/client'

export interface Described {
  message: string
  detail: string | null
}

export function describeError(e: unknown): Described {
  if (e instanceof ApiError) {
    const detail = `HTTP ${e.status} · ${e.code}${e.requestId ? ` · request ${e.requestId}` : ''} · ${e.message}`
    const m = (message: string) => ({ message, detail })
    if (e.code === 'stale_revision') return m('The replay had already moved on. The latest state is now shown; try again.')
    if (e.status === 409 && /limit/i.test(e.message)) return m('This session has reached its mission limit. Reset the current mission instead of starting a new one.')
    if (e.status === 409) return m('Another request for this mission is still running. Wait a moment and try again.')
    if (e.status === 503) return m('The demo is at capacity right now. Try again in a few minutes.')
    if (e.status === 404) return m('That record is not in this session any more. Run the demo again or reset the replay.')
    if (e.status === 403) return m('The request was blocked. Reload the page from the app’s own address.')
    if (e.status === 422) return m('The request was not accepted. Check what you entered and try again.')
    return m('The server hit an error. Try again; if it repeats, reload the page.')
  }
  if (e instanceof TypeError) return { message: 'Could not reach the server. Check your connection and try again.', detail: e.message }
  return { message: e instanceof Error ? e.message : 'Something went wrong. Try again.', detail: null }
}
