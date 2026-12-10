// Dark/light theme: the saved choice wins, otherwise the system preference. Applied to <html>
// before the first render (main.tsx) so there is no flash of the wrong theme.
export type Theme = 'dark' | 'light'
const KEY = 'sentinel-theme'

export function initialTheme(): Theme {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'dark' || saved === 'light') return saved
  } catch {
    // storage blocked (private mode): fall through to the system preference
  }
  return window.matchMedia?.('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
}

export function applyTheme(t: Theme, save = false) {
  document.documentElement.dataset.theme = t
  if (!save) return
  try {
    localStorage.setItem(KEY, t)
  } catch {
    // not persisted; the toggle still works for this page
  }
}

export const currentTheme = (): Theme => (document.documentElement.dataset.theme === 'light' ? 'light' : 'dark')
