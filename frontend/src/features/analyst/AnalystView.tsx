import { useQuery } from '@tanstack/react-query'
import { Send, Sparkles, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button, ErrorNote, Panel, Tag, cx, inputCls } from '../../components/ui'
import { api, type AnalystResponse, type EvidenceRef } from '../../lib/api/client'
import { modeLabel } from '../../lib/format'
import { uuid } from '../../lib/uuid'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { missionKey } from '../mission/replay'
import { type Turn, useAnalystLog } from './log'
import { AnswerText } from './AnswerText'

const SUGGESTED = [
  'How many distinct visits did the blue Ford F150 make, and when?',
  'Why was the loitering alert raised?',
  'Was anyone at the main gate after midnight?',
  'What happened to the drone battery?',
]
const EMPTY: Turn[] = []

export function ModeBadge({ mode, provider, reason }: { mode: string; provider?: string | null; reason?: string | null }) {
  return (
    <Tag className={mode === 'llm' ? 'border-primary/50 text-primary' : 'text-sev-warn'}>{modeLabel(mode, provider, reason)}</Tag>
  )
}

export function PendingDots() {
  return (
    <div role="status" className="flex items-center gap-2 text-[13px] text-muted">
      <span className="flex gap-1" aria-hidden>
        {[0, 1, 2].map((i) => (
          <span key={i} className="h-1.5 w-1.5 animate-bounce rounded-full bg-primary" style={{ animationDelay: `${i * 150}ms` }} />
        ))}
      </span>
      Analyzing mission evidence…
    </div>
  )
}

function EvidenceChips({ evidence }: { evidence: EvidenceRef[] }) {
  const openDrawer = useUi((s) => s.openDrawer)
  if (evidence.length === 0) return <p className="text-xs text-muted">No supporting records were retrieved.</p>
  return (
    <div className="flex flex-wrap gap-1">
      {evidence.map((e) => {
        const label = (
          <>
            <span className="font-mono">{e.id}</span>
            {e.at && <span className="text-muted"> · {e.at}</span>}
          </>
        )
        const openable = e.kind === 'frame' || e.kind === 'alert'
        return openable ? (
          <button
            key={`${e.kind}:${e.id}`}
            type="button"
            title={e.summary}
            onClick={() => openDrawer({ kind: e.kind as 'frame' | 'alert', id: e.id })}
            className="rounded border border-primary/50 px-1.5 py-0.5 text-[11px] text-primary hover:bg-primary/10"
          >
            {e.kind}: {label}
          </button>
        ) : (
          <Tag key={`${e.kind}:${e.id}`}>
            <span title={e.summary}>
              {e.kind}: {label}
            </span>
          </Tag>
        )
      })}
    </div>
  )
}

function Answer({ res }: { res: AnalystResponse }) {
  return (
    <div className="space-y-2 rounded border border-line bg-panel-2 p-3">
      <div className="flex flex-wrap items-center gap-1">
        <ModeBadge mode={res.mode} provider={res.provider} reason={res.fallback_reason} />
        {res.retry_after_s != null && <Tag>retry after {Math.ceil(res.retry_after_s)} s</Tag>}
        {res.truncated && <Tag className="text-sev-warn">results truncated</Tag>}
        <Tag>{Math.round(res.latency_ms)} ms</Tag>
        {res.mode === 'llm' && (
          <Tag>
            {res.rounds} rounds · {res.tool_calls} tool calls
          </Tag>
        )}
      </div>
      {/* Model output is never rendered as HTML: AnswerText builds React elements from the text. */}
      <AnswerText
        text={res.answer}
        links={Object.fromEntries(
          res.evidence.filter((e) => e.kind === 'frame' || e.kind === 'alert').map((e) => [e.id, e.kind as 'frame' | 'alert']),
        )}
      />
      {res.citations_removed.length > 0 && (
        <p className="text-xs text-sev-warn">Removed unsupported citations: {res.citations_removed.join(', ')}</p>
      )}
      <EvidenceChips evidence={res.evidence} />
    </div>
  )
}

export function AnalystView() {
  const { id, snap } = useMissionCtx()
  const turns = useAnalystLog((s) => s.turns[id] ?? EMPTY)
  const push = useAnalystLog((s) => s.push)
  const [text, setText] = useState('')
  const [pending, setPending] = useState(false)
  const ctrl = useRef<AbortController | null>(null)
  const rev = snap.mission.revision

  const summary = useQuery({
    queryKey: [...missionKey(id), 'summary', rev],
    queryFn: ({ signal }) => api.summary(id, signal),
    enabled: false, // on demand: a summary may be a billed model call
    staleTime: Infinity,
  })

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
        push(id, { kind: 'err', id: uuid(), question: q, message: e instanceof Error ? e.message : 'Request failed' })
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
    push(id, { kind: 'err', id: uuid(), question: '', message: 'Cancelled. The server may still finish; its answer is not shown.' })
  }

  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Panel title="AI Analyst" actions={<span className="text-xs text-muted">Read-only. Answers cite retrieved records.</span>}>
        <div className="flex min-h-[50vh] flex-col gap-3 p-3" aria-live="polite">
          {turns.length === 0 && !pending && (
            <p className="text-[13px] text-muted">Ask about recorded observations, episodes, alerts or telemetry for this mission.</p>
          )}
          {turns.map((t) =>
            t.kind === 'q' ? (
              <p key={t.id} className="self-end rounded bg-primary/15 px-3 py-2 text-[13px]">
                {t.text}
              </p>
            ) : t.kind === 'a' ? (
              <Answer key={t.id} res={t.res} />
            ) : (
              <div key={t.id}>
                <ErrorNote error={new Error(t.message)} onRetry={t.question ? () => ask(t.question) : undefined} />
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
            placeholder="e.g. When did the truck leave?"
            onChange={(e) => setText(e.target.value)}
          />
          <Button type="submit" variant="primary" disabled={pending || !text.trim()}>
            <Send size={14} aria-hidden /> Ask
          </Button>
        </form>
      </Panel>
      <div className="flex flex-col gap-3">
        <Panel title="Patrol summary">
          <div className="space-y-2 p-3 text-[13px]">
            {summary.data ? (
              <>
                <ModeBadge mode={summary.data.mode} provider={summary.data.provider} reason={summary.data.fallback_reason} />
                <p>{summary.data.sentence}</p>
                <EvidenceChips evidence={summary.data.evidence} />
              </>
            ) : (
              <p className="text-muted">One factual sentence from the processed mission data.</p>
            )}
            {summary.isFetching && <PendingDots />}
            {summary.isError && <ErrorNote error={summary.error} onRetry={() => summary.refetch()} />}
            <Button onClick={() => summary.refetch()} disabled={summary.isFetching}>
              <Sparkles size={14} aria-hidden /> {summary.data ? 'Refresh summary' : 'Generate summary'}
            </Button>
          </div>
        </Panel>
        <Panel title="Suggested questions">
          <ul className="space-y-1 p-3">
            {SUGGESTED.map((s) => (
              <li key={s}>
                <button
                  type="button"
                  disabled={pending}
                  onClick={() => ask(s)}
                  className="w-full rounded border border-line px-2 py-1.5 text-left text-[13px] text-muted hover:text-text disabled:opacity-50"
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
