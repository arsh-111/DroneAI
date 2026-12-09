// Minimal history router for four views + deep links (no router dependency needed).
import { useSyncExternalStore } from 'react'

export type View = 'overview' | 'incidents' | 'frames' | 'analyst'
export const PATHS: Record<View, string> = { overview: '/', incidents: '/incidents', frames: '/frames', analyst: '/analyst' }

const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())
window.addEventListener('popstate', emit)

function subscribe(l: () => void) {
  listeners.add(l)
  return () => listeners.delete(l)
}

const snapshot = () => window.location.pathname + window.location.search

export function useLocation() {
  const loc = useSyncExternalStore(subscribe, snapshot)
  const url = new URL(loc, window.location.origin)
  const view = (Object.entries(PATHS).find(([, p]) => p === url.pathname)?.[0] ?? 'overview') as View
  return { view, missionId: url.searchParams.get('m') }
}

/** Navigate keeping (or replacing) the mission query parameter. */
export function navigate(view: View, missionId?: string | null, replace = false) {
  const url = new URL(window.location.href)
  url.pathname = PATHS[view]
  if (missionId !== undefined) {
    if (missionId) url.searchParams.set('m', missionId)
    else url.searchParams.delete('m')
  }
  window.history[replace ? 'replaceState' : 'pushState'](null, '', url)
  emit()
}
