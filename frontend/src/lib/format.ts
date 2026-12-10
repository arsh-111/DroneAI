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

// Fallback reasons, in operator words. Codes stay out of the UI (copy rule C).
const AI_OFF = new Set(['llm_disabled', 'no_key', 'model_not_configured', 'model_not_supported', 'provider_not_supported'])
const WHY: Record<string, string> = {
  timeout: 'it took too long',
  rate_limited: 'the provider is rate limiting',
  provider_error: 'the provider returned an error',
  provider_unreachable: 'the provider could not be reached',
  auth_error: 'the provider rejected the key',
  invalid_output: 'its answer could not be used',
  output_truncated: 'its answer could not be used',
  refusal: 'its answer could not be used',
  round_limit: 'its answer could not be used',
  busy: 'it is busy with another question',
  session_budget: 'this session reached its question limit',
}

/** UI label contract (D-025, plain words in Phase 7): AI vs rule-based, never the model ID, and a
 * fallback is never labelled AI even when a provider is named. */
export function modeLabel(mode: string, provider: string | null | undefined, reason: string | null | undefined): string {
  if (mode === 'llm' && provider) {
    const name = provider === 'groq' ? 'Groq' : provider === 'anthropic' ? 'Anthropic' : provider
    return `AI analyst (${name})`
  }
  if (!reason || AI_OFF.has(reason)) return 'Rule-based answers (AI off)'
  if (reason === 'spend_cap') return 'Rule-based answers (AI budget used up)'
  return `Rule-based answer (AI unavailable: ${WHY[reason] ?? 'it could not answer'})`
}
