// WCAG contrast of the theme tokens as they ship: reads src/index.css itself (not a copy of the
// hex codes), so changing a token to a failing value fails this test.
/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

// Read from disk: Vitest stubs CSS imports (even ?raw) to an empty string.
const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8') // Vitest runs from frontend/

function block(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`)
  expect(start, `${selector} block missing from index.css`).toBeGreaterThanOrEqual(0)
  const body = css.slice(start, css.indexOf('}', start))
  return Object.fromEntries([...body.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)].map((m) => [m[1], m[2]]))
}

const lum = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const ratio = (a: string, b: string) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

const TEXT = ['ink', 'ink-muted', 'signal', 'sev-red', 'sev-amber', 'sev-green'] // body-size text: 4.5:1
const BACKGROUNDS = ['ground', 'surface', 'surface-2']
const THEMES = { dark: "[data-theme='dark']", light: "[data-theme='light']" }

test('the contrast helper matches known WCAG values', () => {
  expect(ratio('#000000', '#ffffff')).toBeCloseTo(21, 5)
  expect(ratio('#777777', '#ffffff')).toBeCloseTo(4.48, 2)
})

for (const [name, sel] of Object.entries(THEMES)) {
  test(`${name} theme: every text token reaches 4.5:1 and the control edge 3:1 on ground and surface`, () => {
    const t = block(sel)
    for (const k of [...TEXT, ...BACKGROUNDS, 'edge']) expect(t[k], `--${k} missing in ${name}`).toBeDefined()
    const fails: string[] = []
    for (const bg of BACKGROUNDS)
      for (const fg of TEXT) if (ratio(t[fg], t[bg]) < 4.5) fails.push(`${fg} on ${bg}: ${ratio(t[fg], t[bg]).toFixed(2)}`)
    for (const bg of ['ground', 'surface'])
      if (ratio(t.edge, t[bg]) < 3) fails.push(`edge on ${bg}: ${ratio(t.edge, t[bg]).toFixed(2)}`)
    // Primary buttons: ground-coloured text on a solid signal fill.
    if (ratio(t.ground, t.signal) < 4.5) fails.push(`ground on signal (primary button): ${ratio(t.ground, t.signal).toFixed(2)}`)
    expect(fails).toEqual([])
  })
}
