import { useQuery } from '@tanstack/react-query'
import { Send, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button, ErrorNote, Panel, Tag, cx, inputCls } from '../../components/ui'
import { api, type AnalystResponse, type EvidenceRef } from '../../lib/api/client'
import { modeLabel, ruleLabel, titleCase } from '../../lib/format'
import { uuid } from '../../lib/uuid'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { useAlerts } from '../mission/hooks'
import { PatrolSummary } from '../mission/PatrolSummary'
import { missionKey } from '../mission/replay'
import { type Turn, useAnalystLog } from './log'

/** Suggested questions from this mission's own records, so they fit the scenario being replayed. */
function useSuggestions(): string[] {
  const { id } = useMissionCtx()
  const alerts = useAlerts()
  const events = useQuery({
    queryKey: [...missionKey(id), 'events', 'all'],
    queryFn: ({ signal }) => api.events(id, { limit: 100 }, signal),
  })
  const out: string[] = []
  // The described vehicle with the most observed entries.
  const entries = new Map<string, number>()
  for (const e of events.data?.items ?? []) {
    if (!(e.attributes.make || e.attributes.model)) continue
    const desc = [e.attributes.color, e.attributes.make, e.attributes.model].filter(Boolean).join(' ')
    entries.set(desc, (entries.get(desc) ?? 0) + (e.kind === 'entry' ? 1 : 0))
  }
  const top = [...entries].sort((a, b) => b[1] - a[1])[0]
  if (top) out.push(`How many distinct visits did the ${top[0]} make, and when?`)
  const rules = [...new Set((alerts.data?.items ?? []).map((a) => a.rule_id))].slice(0, 2)
  for (const r of rules) out.push(`Why was the ${ruleLabel(r).toLowerCase()} alert raised?`)
  const person = events.data?.items.find((e) => e.category === 'person')
  if (person) out.push(`When was a person seen at the ${titleCase(person.zone).toLowerCase()}?`)
  out.push('What happened to the drone battery?')
  return out
}
const EMPTY: Turn[] = []

export function ModeBadge({ mode, provider, reason }: { mode: string; provider?: string | null; reason?: string | null }) {
  return (
    <Tag className={mode === 'llm' ? 'border-primary text-primary' : 'text-text'}>{modeLabel(mode, provider, reason)}</Tag>
  )
}

export function PendingDots() {
  return (
    <div role="status" className="flex items-center gap-2 text-[13px] text-muted">
      <span className="flex gap-1" aria-hidden>
        {[0, 1, 2].map((i) => (
          <span key={i} className="h-1.5 w-1.5 animate-bounce rounded-full bg-primary motion-reduce:animate-none" style={{ animationDelay: `${i * 150}ms` }} />
        ))}
      </span>
      Analyzing mission evidence…
    </div>
  )
}

function EvidenceChips({ evidence }: { evidence: EvidenceRef[] }) {
  const openDrawer = useUi((s) => s.openDrawer)
  if (evidence.length === 0) return <p className="text-xs text-muted">No supporting records were retrieved for this answer.</p>
  return (
    <div className="flex flex-wrap gap-1">
      {evidence.map((e) => {
        const text = `${titleCase(e.kind)}${e.at ? ` at ${e.at}` : ''}`
        const openable = e.kind === 'frame' || e.kind === 'alert'
        return openable ? (
          <button
            key={`${e.kind}:${e.id}`}
            type="button"
            title={e.summary}
            onClick={() => openDrawer({ kind: e.kind as 'frame' | 'alert', id: e.id })}
            className="rounded-[var(--radius-panel)] border border-primary px-1.5 py-0.5 text-xs text-primary hover:bg-panel-2"
          >
            <span className="sr-only">Open {e.kind}: {e.id},</span> {text}
          </button>
        ) : (
          <Tag key={`${e.kind}:${e.id}`}>
            <span title={`${e.id}: ${e.summary}`}>{text}</span>
          </Tag>
        )
      })}
    </div>
  )
}

function Answer({ res }: { res: AnalystResponse }) {
  return (
    <div className="space-y-2 border border-line bg-panel-2 p-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <ModeBadge mode={res.mode} provider={res.provider} reason={res.fallback_reason} />
        <span className="tabular-nums">Answered in {Math.round(res.latency_ms)} ms</span>
        {res.mode === 'llm' && <span className="tabular-nums">{res.tool_calls} record lookups</span>}
        {res.truncated && <span className="text-sev-warn">Some lookups returned more records than shown</span>}
      </div>
      {res.fallback_reason === 'spend_cap' && (
        <p role="status" className="text-sm">
          The AI budget for this demo is used up, so this answer comes from the rule-based analyst. You can keep asking.
        </p>
      )}
      {res.retry_after_s != null && <p className="text-xs text-muted">AI answers may work again in about {Math.ceil(res.retry_after_s)} s.</p>}
      {/* Plain text only: model output is never rendered as HTML. */}
      <p className="text-sm leading-relaxed whitespace-pre-wrap">{res.answer}</p>
      {res.citations_removed.length > 0 && (
        <p className="text-xs text-sev-warn">
          References the AI gave that did not match any retrieved record were removed: {res.citations_removed.join(', ')}
        </p>
      )}
      <EvidenceChips evidence={res.evidence} />
    </div>
  )
}

export function AnalystView() {
  const { id } = useMissionCtx()
  const turns = useAnalystLog((s) => s.turns[id] ?? EMPTY)
  const push = useAnalystLog((s) => s.push)
  const [text, setText] = useState('')
  const [pending, setPending] = useState(false)
  const ctrl = useRef<AbortController | null>(null)

  const suggested = useSuggestions()

  const ask = async (question: string) => {
    const q = question.trim()
    if (!q || pending) return
    const epoch = useUi.getState().epoch
    const c = new AbortController()
    ctrl.current = c
    setPending(true)
    setText('')
    push(id, { kind: 'q', id: uuid(), text: q })
    try {
      const res = await api.ask(id, q, c.signal)
      if (useUi.getState().epoch === epoch) push(id, { kind: 'a', id: res.request_id, res })
    } catch (e) {
      if (!c.signal.aborted && useUi.getState().epoch === epoch)
        push(id, { kind: 'err', id: uuid(), question: q, error: e })
    } finally {
      if (ctrl.current === c) {
        ctrl.current = null
        setPending(false)
      }
    }
  }
  const cancel = () => {
    ctrl.current?.abort()
    ctrl.current = null
    setPending(false)
    push(id, { kind: 'err', id: uuid(), question: '', error: new Error('Cancelled. The server may still finish; its answer is not shown.') })
  }

  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Panel title="Analyst" actions={<span className="text-xs text-muted">Read-only. Answers cite the records they used.</span>}>
        <div className="flex min-h-[50vh] flex-col gap-3 p-3" aria-live="polite">
          {turns.length === 0 && !pending && (
            <p className="text-sm text-muted">Ask about what the patrol recorded: sightings, visits, alerts or drone telemetry. Pick a suggested question to start.</p>
          )}
          {turns.map((t) =>
            t.kind === 'q' ? (
              <p key={t.id} className="max-w-[80%] self-end border border-edge bg-panel-2 px-3 py-2 text-sm">
                {t.text}
              </p>
            ) : t.kind === 'a' ? (
              <Answer key={t.id} res={t.res} />
            ) : (
              <div key={t.id}>
                <ErrorNote error={t.error} onRetry={t.question ? () => ask(t.question) : undefined} />
              </div>
            ),
          )}
          {pending && (
            <div className="flex items-center gap-3">
              <PendingDots />
              <Button variant="ghost" className="text-xs" onClick={cancel}>
                <X size={12} aria-hidden /> Cancel
              </Button>
            </div>
          )}
        </div>
        <form
          className="flex gap-2 border-t border-line p-3"
          onSubmit={(e) => {
            e.preventDefault()
            void ask(text)
          }}
        >
          <input
            aria-label="Question for the analyst"
            className={cx(inputCls, 'flex-1')}
            value={text}
            maxLength={500}
            placeholder="Ask about this patrol"
            onChange={(e) => setText(e.target.value)}
          />
          <Button type="submit" variant="primary" disabled={pending || !text.trim()}>
            <Send size={14} aria-hidden /> Ask
          </Button>
        </form>
      </Panel>
      <div className="flex flex-col gap-3">
        <PatrolSummary className="border border-line" />
        <Panel title="Suggested questions">
          <ul className="space-y-1 p-3">
            {suggested.map((s) => (
              <li key={s}>
                <button
                  type="button"
                  disabled={pending}
                  onClick={() => ask(s)}
                  className="w-full rounded-[var(--radius-panel)] border border-edge px-2 py-1.5 text-left text-sm hover:bg-panel-2 disabled:opacity-50"
                >
                  {s}
                </button>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
    </div>
  )
}
