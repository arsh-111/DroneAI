// Plain-language alert text built only from API fields. A number (duration, threshold, battery)
// appears only when the alert's own rationale contains it; nothing is written per demo.
import type { Alert } from './api/client'
import { fmtTime, ruleLabel, titleCase } from './format'

export interface RationaleNumbers {
  observedS?: number
  thresholdS?: number
  batteryPct?: number
  batteryLimitPct?: number
}

export function rationaleNumbers(r: string): RationaleNumbers {
  const num = (re: RegExp) => {
    const m = r.match(re)
    return m ? Number(m[1]) : undefined
  }
  const battery = r.match(/Battery (\d+(?:\.\d+)?)% <= (\d+(?:\.\d+)?)%/)
  return {
    observedS: num(/\bfor (\d+(?:\.\d+)?) s\b/),
    thresholdS: num(/\(threshold (\d+(?:\.\d+)?) s\)/) ?? num(/\(> (\d+(?:\.\d+)?) s\)/),
    batteryPct: battery ? Number(battery[1]) : undefined,
    batteryLimitPct: battery ? Number(battery[2]) : undefined,
  }
}

const zoneText = (z: string | null | undefined) => (z ? titleCase(z) : 'an unknown zone')

/** Evidence times (frame and event refs with a time), ascending. */
export function evidenceTimes(a: Alert): number[] {
  return a.evidence
    .map((e) => (e.at ? Date.parse(e.at) : NaN))
    .filter((t) => !Number.isNaN(t))
    .sort((x, y) => x - y)
}

export function fmtSpan(ms: number): string {
  const s = Math.round(ms / 1000)
  if (s < 60) return `${s} s`
  const m = Math.floor(s / 60)
  return s % 60 ? `${m} min ${s % 60} s` : `${m} min`
}

/** "Why this fired", in one or two sentences, from alert fields and evidence only. */
export function whySentence(a: Alert, tz: string, withRule = true): string {
  const parts = [
    withRule
      ? `${ruleLabel(a.rule_id)} at ${zoneText(a.zone)}, ${fmtTime(a.event_time, tz)}.`
      : `Fired at ${zoneText(a.zone)} at ${fmtTime(a.event_time, tz)}.`,
  ]
  const n = rationaleNumbers(a.rationale)
  if (n.observedS !== undefined && n.thresholdS !== undefined)
    parts.push(`Observed for ${n.observedS} s; the rule's threshold is ${n.thresholdS} s.`)
  else if (n.observedS !== undefined) parts.push(`Observed for ${n.observedS} s.`)
  if (n.batteryPct !== undefined && n.batteryLimitPct !== undefined)
    parts.push(`Battery at ${n.batteryPct}%, at or below the ${n.batteryLimitPct}% limit.`)
  const frames = a.evidence.filter((e) => e.kind === 'frame' && e.at)
  if (frames.length === 1) parts.push(`Based on 1 evidence frame at ${fmtTime(frames[0].at, tz)}.`)
  else if (frames.length > 1) {
    const ts = frames.map((e) => Date.parse(e.at as string)).sort((x, y) => x - y)
    parts.push(
      `Based on ${frames.length} evidence frames from ${fmtTime(new Date(ts[0]).toISOString(), tz)} to ${fmtTime(new Date(ts[ts.length - 1]).toISOString(), tz)}.`,
    )
  }
  return parts.join(' ')
}

/** Rule-based patrol sentence from alert records only (used when no AI summary is available). */
export function alertsSentence(alerts: Alert[], tz: string): string | null {
  if (alerts.length === 0) return null
  const sorted = [...alerts].sort((x, y) => Date.parse(x.event_time) - Date.parse(y.event_time))
  const open = alerts.filter((a) => a.status === 'open').length
  const last = sorted[sorted.length - 1]
  const count = `${alerts.length} ${alerts.length === 1 ? 'alert' : 'alerts'} so far (${open} open).`
  return `${count} Most recent: ${ruleLabel(last.rule_id)} at ${zoneText(last.zone)}, ${fmtTime(last.event_time, tz)}.`
}
