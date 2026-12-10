// The alert detail: why it fired (from alert fields only), the observed span drawn from evidence
// times only, the evidence frames, what to do, and the technical record behind a disclosure.
import { MapPin } from 'lucide-react'
import { navigate } from '../../app/router'
import { Button, ErrorNote, SeverityBadge, Skeleton } from '../../components/ui'
import { evidenceTimes, fmtSpan, whySentence } from '../../lib/alertText'
import { api, type Alert } from '../../lib/api/client'
import { fmtTime, ruleLabel, titleCase } from '../../lib/format'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { useAlertDetail } from './alertBits'

/** Evidence times on one line: first to last evidence, one tick per record. No threshold drawn. */
function ObservedSpan({ a }: { a: Alert }) {
  const { tz } = useMissionCtx()
  const ts = evidenceTimes(a)
  if (ts.length === 0) return null
  const [lo, hi] = [ts[0], ts[ts.length - 1]]
  const pos = (t: number) => (hi === lo ? 0 : ((t - lo) / (hi - lo)) * 100)
  return (
    <figure className="space-y-1">
      <figcaption className="text-xs text-muted">
        {ts.length === 1
          ? `One evidence record, at ${fmtTime(new Date(lo).toISOString(), tz)}.`
          : `Evidence spans ${fmtSpan(hi - lo)}, from the first to the last of ${ts.length} records.`}
      </figcaption>
      <div className="relative mx-1.5 h-5" aria-hidden>
        <div className="absolute top-1/2 h-0.5 w-full -translate-y-1/2 bg-line" />
        {ts.length > 1 && <div className="absolute top-1/2 h-1 -translate-y-1/2 bg-sev-high" style={{ left: 0, right: 0 }} />}
        {ts.map((t, i) => (
          <span key={i} className="absolute top-0 h-5 w-0.5 -translate-x-1/2 bg-text" style={{ left: `${pos(t)}%` }} />
        ))}
      </div>
      <div className="flex justify-between text-xs tabular-nums text-muted">
        <span>{fmtTime(new Date(lo).toISOString(), tz)}</span>
        {ts.length > 1 && <span>{fmtTime(new Date(hi).toISOString(), tz)}</span>}
      </div>
    </figure>
  )
}

function EvidenceFrames({ a }: { a: Alert }) {
  const { id, tz } = useMissionCtx()
  const openDrawer = useUi((s) => s.openDrawer)
  return (
    <ul className="grid grid-cols-2 gap-2 sm:grid-cols-[repeat(auto-fill,minmax(150px,1fr))]">
      {a.evidence.map((e) =>
        e.kind === 'frame' ? (
          <li key={`${e.kind}:${e.ref}`}>
            <button
              type="button"
              onClick={() => openDrawer({ kind: 'frame', id: e.ref })}
              className="group flex w-full flex-col gap-1 text-left"
            >
              <img
                loading="lazy"
                src={api.frameImageUrl(id, e.ref)}
                alt=""
                className="aspect-video w-full border border-line bg-shell object-cover group-hover:border-primary"
              />
              <span className="text-xs font-semibold tabular-nums">
                <span className="sr-only">Open frame {e.ref} at</span> {fmtTime(e.at, tz)}
              </span>{' '}
              <span className="line-clamp-2 text-xs text-muted">{e.summary}</span>
            </button>
          </li>
        ) : (
          <li key={`${e.kind}:${e.ref}`} className="border border-line p-2 text-xs">
            <span className="font-semibold tabular-nums">{fmtTime(e.at, tz)}</span>
            <span className="block text-muted">{e.summary}</span>
          </li>
        ),
      )}
    </ul>
  )
}

export function AlertDetailBody({ aid }: { aid: string }) {
  const { tz } = useMissionCtx()
  const q = useAlertDetail(aid)
  if (q.isLoading) return <Skeleton className="h-60" />
  if (q.isError) return <ErrorNote error={q.error} onRetry={() => q.refetch()} />
  if (!q.data) return null
  const { alert: a, dispatches } = q.data
  const viewOnMap = () => {
    const ui = useUi.getState()
    ui.setFocusZone(a.zone ?? null)
    ui.openDrawer(null)
    navigate('overview')
  }
  return (
    <article className="space-y-4" aria-labelledby={`alert-${a.alert_id}`}>
      <header className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityBadge severity={a.severity} />
          <span className="text-xs text-muted">{a.status === 'open' ? 'Open' : titleCase(a.status)}</span>
        </div>
        <h2 id={`alert-${a.alert_id}`} className="font-display text-xl font-semibold">
          {ruleLabel(a.rule_id)}
        </h2>
        <p className="font-display text-lg leading-snug font-semibold">{whySentence(a, tz, false)}</p>
      </header>
      <ObservedSpan a={a} />
      <section className="space-y-2">
        <h3 className="text-sm font-semibold">Evidence ({a.evidence.length})</h3>
        <EvidenceFrames a={a} />
      </section>
      <section className="space-y-1 text-sm">
        <h3 className="font-semibold">What to do</h3>
        <p>{a.recommendation}</p>
        <p className="text-muted">
          This is a configured risk signal, not proof of wrongdoing. Matching descriptions do not establish who someone is.
        </p>
      </section>
      <section className="space-y-1 text-sm">
        <h3 className="font-semibold">What the rule recorded</h3>
        <p>{a.rationale}</p>
      </section>
      {a.zone && (
        <Button onClick={viewOnMap}>
          <MapPin size={14} aria-hidden /> View {titleCase(a.zone)} on map
        </Button>
      )}
      <details className="text-xs text-muted">
        <summary className="cursor-pointer text-sm">Technical details</summary>
        <dl className="mt-2 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
          <dt>Rule ID</dt>
          <dd>{a.rule_id}</dd>
          <dt>Policy</dt>
          <dd>{a.policy_version}</dd>
          <dt>Alert ID</dt>
          <dd className="break-all">{a.alert_id}</dd>
          <dt>Event time</dt>
          <dd>{fmtTime(a.event_time, tz, true)} (simulated patrol time)</dd>
          <dt>Raised at</dt>
          <dd>{fmtTime(a.processed_at, tz, true)} (when the replay step processed it)</dd>
          <dt>Local delivery</dt>
          <dd>
            {a.dispatch_status}
            {dispatches.map((d, i) => (
              <span key={i}>
                {' '}
                ({d.status}
                {d.error ? `: ${d.error}` : ''})
              </span>
            ))}
          </dd>
        </dl>
      </details>
    </article>
  )
}
