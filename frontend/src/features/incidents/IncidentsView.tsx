import { useState } from 'react'
import { Button, Empty, ErrorNote, Field, Panel, SeverityBadge, Skeleton, Tag, inputCls } from '../../components/ui'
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
    <Panel title="Incidents" actions={<Tag>{alerts.data?.total ?? 0} matching</Tag>}>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-3 py-2">
        <Field label="Severity">
          <select className={inputCls} value={f.severity ?? ''} onChange={set('severity')}>
            <option value="">Any</option>
            {['CRITICAL', 'HIGH', 'MEDIUM', 'INFO'].map((s) => (
              <option key={s}>{s}</option>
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
        <table className="w-full min-w-[720px] text-left text-[13px]">
          <thead className="text-xs text-muted">
            <tr className="border-b border-line">
              <th className="px-3 py-2 font-medium">Severity</th>
              <th className="px-3 py-2 font-medium">Rule</th>
              <th className="px-3 py-2 font-medium">Zone</th>
              <th className="px-3 py-2 font-medium">Event time</th>
              <th className="px-3 py-2 font-medium">Processed</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Evidence</th>
            </tr>
          </thead>
          <tbody>
            {items.map((a) => (
              <tr key={a.alert_id} className="border-b border-line/60 hover:bg-panel-2">
                <td className="px-3 py-2">
                  <SeverityBadge severity={a.severity} />
                </td>
                <td className="px-3 py-2">
                  <button type="button" className="text-left text-primary hover:underline" onClick={() => openDrawer({ kind: 'alert', id: a.alert_id })}>
                    {ruleLabel(a.rule_id)}
                  </button>
                </td>
                <td className="px-3 py-2">{a.zone ? titleCase(a.zone) : 'unknown'}</td>
                <td className="px-3 py-2 font-mono text-xs">{fmtTime(a.event_time, tz, true)}</td>
                <td className="px-3 py-2 font-mono text-xs text-muted">{new Date(a.processed_at).toLocaleTimeString()}</td>
                <td className="px-3 py-2">{a.status}</td>
                <td className="px-3 py-2 font-mono text-xs">{a.evidence.length}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {alerts.isLoading && <Skeleton className="m-3 h-20" />}
        {alerts.isSuccess && items.length === 0 && (
          <Empty title="No incidents match">Process more frames on the Overview, or clear the filters.</Empty>
        )}
      </div>
    </Panel>
  )
}
