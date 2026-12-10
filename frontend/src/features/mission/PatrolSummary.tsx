// One-sentence patrol summary. In AI mode it is fetched once, when the replay has its first alert
// (the server checks the spend cap before any model call and caches per revision); "Update summary"
// fetches again on request. In rule-based mode, or when the AI summary falls back or fails, the
// sentence is built from alert records only, and the panel says so.
import { useQuery } from '@tanstack/react-query'
import { Sparkles } from 'lucide-react'
import { Button, cx } from '../../components/ui'
import { alertsSentence } from '../../lib/alertText'
import { api } from '../../lib/api/client'
import { modeLabel } from '../../lib/format'
import { useMissionCtx } from './context'
import { useAlerts } from './hooks'
import { missionKey } from './replay'

function usePatrolSummary() {
  const { id, snap } = useMissionCtx()
  const health = useQuery({ queryKey: ['health'], queryFn: ({ signal }) => api.health(signal), refetchInterval: 30_000 })
  const ai = health.data?.reasoning_mode === 'llm'
  const summary = useQuery({
    queryKey: [...missionKey(id), 'summary'],
    queryFn: ({ signal }) => api.summary(id, signal),
    enabled: ai && snap.alerts_total > 0,
    staleTime: Infinity,
    retry: false,
  })
  return { ai, summary }
}

export function PatrolSummary({ className }: { className?: string }) {
  const { snap, tz } = useMissionCtx()
  const { ai, summary } = usePatrolSummary()
  const alerts = useAlerts()
  const fromAlerts = alertsSentence(alerts.data?.items ?? [], tz) ?? 'No rule has fired in the frames replayed so far.'
  const s = summary.data
  const aiOk = ai && s?.mode === 'llm'
  const sentence = aiOk ? s.sentence : fromAlerts
  let label = 'Built from alert records'
  let note: string | null = null
  if (aiOk) label = modeLabel(s.mode, s.provider, s.fallback_reason)
  else if (ai && s?.fallback_reason === 'spend_cap') {
    label = modeLabel(s.mode, s.provider, s.fallback_reason)
    note = 'The AI budget for this demo is used up, so this sentence is built from the alert records. Everything else keeps working.'
  } else if (ai && s) {
    label = modeLabel(s.mode, s.provider, s.fallback_reason)
    note = 'The AI summary was not available, so this sentence is built from the alert records.'
  } else if (ai && summary.isError) note = 'The AI summary could not be fetched, so this sentence is built from the alert records.'
  const outdated = aiOk && s.mission_revision !== snap.mission.revision
  return (
    <section aria-labelledby="patrol-summary" className={cx('bg-panel px-4 py-3', className)}>
      <h2 id="patrol-summary" className="sr-only">
        Patrol summary
      </h2>
      <p className="max-w-[72ch] font-display text-lg leading-snug font-semibold">{summary.isFetching && !s ? 'Writing the patrol summary…' : sentence}</p>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
        <span>{label}</span>
        {note && <span role="status">{note}</span>}
        {outdated && <span>The replay has moved on since this summary was written.</span>}
        {ai && (
          <Button variant="ghost" className="!px-1 !py-0 text-xs" disabled={summary.isFetching} onClick={() => summary.refetch()}>
            <Sparkles size={12} aria-hidden /> {s ? 'Update summary' : 'Write summary'}
          </Button>
        )}
      </div>
    </section>
  )
}
