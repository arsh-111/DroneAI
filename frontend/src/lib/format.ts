// Display helpers. Times are shown in the property's timezone (mission.display_timezone).

export function fmtTime(iso: string | null | undefined, tz: string, withDate = false): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: tz,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
    ...(withDate ? { day: '2-digit', month: 'short' } : {}),
  }).format(d)
}

export function tzLabel(tz: string, iso?: string | null): string {
  const d = iso ? new Date(iso) : new Date()
  const part = new Intl.DateTimeFormat('en-GB', { timeZone: tz, timeZoneName: 'shortOffset' })
    .formatToParts(d)
    .find((p) => p.type === 'timeZoneName')
  return part ? `${tz} (${part.value})` : tz
}

export const titleCase = (s: string | null | undefined) =>
  s ? s.replaceAll('_', ' ').replace(/^\w/, (c) => c.toUpperCase()) : '—'

export const RULE_LABEL: Record<string, string> = {
  night_loitering: 'Potential nighttime loitering',
  restricted_entry: 'Restricted zone entry',
  repeat_vehicle_visit: 'Matching repeat visits',
  fire_smoke: 'Possible fire/smoke',
  battery_low: 'Low battery',
  battery_critical: 'Critical battery',
  telemetry_interruption: 'Telemetry interruption',
}
export const ruleLabel = (id: string) => RULE_LABEL[id] ?? titleCase(id)

export const ZONES = ['main_gate', 'garage', 'driveway', 'perimeter', 'warehouse', 'dock'] as const

/** "HH:MM[:SS]" in the mission's local time -> ISO with the mission's offset. Resolved on the
 * mission start date, or the next day when that would be before the start (missions crossing midnight). */
export function localToIso(hhmm: string, missionStartIso: string): string | undefined {
  if (!/^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$/.test(hhmm)) return undefined
  const m = missionStartIso.match(/^(\d{4})-(\d{2})-(\d{2})T.*?([+-]\d{2}:\d{2}|Z)$/)
  if (!m) return undefined
  const time = hhmm.length === 5 ? `${hhmm}:00` : hhmm
  const sameDay = `${m[1]}-${m[2]}-${m[3]}T${time}${m[4]}`
  if (Date.parse(sameDay) >= Date.parse(missionStartIso)) return sameDay
  const next = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] + 1)).toISOString().slice(0, 10)
  return `${next}T${time}${m[4]}`
}

/** UI label contract (D-025): "AI: Groq" vs "Deterministic (no LLM): <reason>". Never the model ID. */
export function modeLabel(mode: string, provider: string | null | undefined, reason: string | null | undefined): string {
  if (mode === 'llm' && provider) {
    const name = provider === 'groq' ? 'Groq' : provider === 'anthropic' ? 'Anthropic' : provider
    return `AI: ${name}`
  }
  return `Deterministic (no LLM): ${reason ?? 'unavailable'}`
}
