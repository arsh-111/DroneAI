import { useState } from 'react'
import { Button, Empty, ErrorNote, Field, Panel, SeverityBadge, Skeleton, cx, inputCls } from '../../components/ui'
import { sevBar } from './alertBits'
import { RULE_LABEL, ZONES, fmtTime, ruleLabel, titleCase } from '../../lib/format'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { useAlerts } from '../mission/hooks'

type Filters = { severity?: string; rule_id?: string; zone?: string; status?: string }

export function IncidentsView() {
  const { tz } = useMissionCtx()
  const [f, setF] = useState<Filters>({})
  const alerts = useAlerts(f)
  const openDrawer = useUi((s) => s.openDrawer)
  const set = (k: keyof Filters) => (e: React.ChangeEvent<HTMLSelectElement>) => setF({ ...f, [k]: e.target.value || undefined })
  const items = alerts.data?.items ?? []
  return (
    <Panel title="Incidents" actions={<span className="text-xs text-muted">{alerts.data?.total ?? 0} matching</span>}>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-3 py-2">
        <Field label="Severity">
          <select className={inputCls} value={f.severity ?? ''} onChange={set('severity')}>
            <option value="">Any</option>
            {['CRITICAL', 'HIGH', 'MEDIUM', 'INFO'].map((s) => (
              <option key={s} value={s}>
                {titleCase(s.toLowerCase())}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Rule">
          <select className={inputCls} value={f.rule_id ?? ''} onChange={set('rule_id')}>
            <option value="">Any</option>
            {Object.entries(RULE_LABEL).map(([id, l]) => (
              <option key={id} value={id}>
                {l}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Zone">
          <select className={inputCls} value={f.zone ?? ''} onChange={set('zone')}>
            <option value="">Any</option>
            {ZONES.map((z) => (
              <option key={z} value={z}>
                {titleCase(z)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Status">
          <select className={inputCls} value={f.status ?? ''} onChange={set('status')}>
            <option value="">Any</option>
            <option value="open">Open</option>
            <option value="resolved">Resolved</option>
          </select>
        </Field>
        <Button variant="ghost" onClick={() => setF({})} disabled={Object.keys(f).length === 0}>
          Reset filters
        </Button>
      </div>
      {alerts.isError && <ErrorNote error={alerts.error} onRetry={() => alerts.refetch()} />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="text-xs text-muted">
            <tr className="border-b border-line">
              <th className="w-[3px] p-0">
                <span className="sr-only">Severity colour</span>
              </th>
              <th className="px-3 py-2 font-semibold">Severity</th>
              <th className="px-3 py-2 font-semibold">Alert</th>
              <th className="px-3 py-2 font-semibold">Zone</th>
              <th className="px-3 py-2 font-semibold">Patrol time</th>
              <th className="px-3 py-2 font-semibold">Raised at</th>
              <th className="px-3 py-2 font-semibold">Status</th>
              <th className="px-3 py-2 font-semibold">Evidence</th>
            </tr>
          </thead>
          <tbody>
            {items.map((a) => (
              <tr key={a.alert_id} className="border-b border-line hover:bg-panel-2">
                <td aria-hidden className={cx('w-[3px] p-0', sevBar(a.severity))} />
                <td className="px-3 py-2">
                  <SeverityBadge severity={a.severity} />
                </td>
                <td className="px-3 py-2">
                  <button type="button" className="text-left font-semibold text-primary hover:underline" onClick={() => openDrawer({ kind: 'alert', id: a.alert_id })}>
                    {ruleLabel(a.rule_id)}
                  </button>
                </td>
                <td className="px-3 py-2">{a.zone ? titleCase(a.zone) : 'Unknown'}</td>
                <td className="px-3 py-2 tabular-nums">{fmtTime(a.event_time, tz, true)}</td>
                <td className="px-3 py-2 tabular-nums text-muted" title="When the replay step processed it, in the property's time zone">
                  {fmtTime(a.processed_at, tz, true)}
                </td>
                <td className="px-3 py-2">{a.status === 'open' ? 'Open' : titleCase(a.status)}</td>
                <td className="px-3 py-2 tabular-nums">{a.evidence.length}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {alerts.isLoading && <Skeleton className="m-3 h-20" />}
        {alerts.isSuccess && items.length === 0 && (
          <Empty title="No alerts match">Clear the filters, or continue the replay on the Overview.</Empty>
        )}
      </div>
    </Panel>
  )
}
