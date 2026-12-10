import * as Tabs from '@radix-ui/react-tabs'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Button, Empty, ErrorNote, Field, Panel, Skeleton, Tag, cx, inputCls } from '../../components/ui'
import { api, type FrameQuery } from '../../lib/api/client'
import { ZONES, fmtTime, localToIso, titleCase } from '../../lib/format'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from '../mission/context'
import { missionKey } from '../mission/replay'

const PAGE = 25
const OBJECTS = ['vehicle', 'truck', 'van', 'car', 'person', 'fire_smoke', 'animal', 'package']

function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return v
}

const tabCls =
  'border-b-2 border-transparent px-3 py-1.5 text-sm text-muted hover:text-text data-[state=active]:border-primary data-[state=active]:font-semibold data-[state=active]:text-text'

export function ExplorerView() {
  return (
    <Tabs.Root defaultValue="frames" className="flex flex-col gap-3">
      <Tabs.List aria-label="Search views" className="flex gap-1 border-b border-line">
        <Tabs.Trigger value="frames" className={tabCls}>
          Frames
        </Tabs.Trigger>
        <Tabs.Trigger value="episodes" className={tabCls}>
          Visits and activity
        </Tabs.Trigger>
      </Tabs.List>
      <Tabs.Content value="frames">
        <FramesTable />
      </Tabs.Content>
      <Tabs.Content value="episodes">
        <EpisodesTable />
      </Tabs.Content>
    </Tabs.Root>
  )
}

function FramesTable() {
  const { id, snap, tz } = useMissionCtx()
  const openDrawer = useUi((s) => s.openDrawer)
  const [keyword, setKeyword] = useState('')
  // One-shot preset from the "Truck visits" demo path; read once, then cleared.
  const [object, setObject] = useState(() => {
    const p = useUi.getState().searchPreset
    if (p) useUi.getState().setSearchPreset(null)
    return p?.object ?? ''
  })
  const [zone, setZone] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const kw = useDebounced(keyword.trim())
  // Page is tied to the filter set: any filter change returns to the first page.
  const sig = JSON.stringify([kw, object, zone, from, to])
  const [paging, setPaging] = useState({ sig, page: 0 })
  const page = paging.sig === sig ? paging.page : 0
  const setPage = (p: number) => setPaging({ sig, page: p })
  const ref = snap.mission.started_at
  const q: FrameQuery = {
    keyword: kw || undefined,
    object_type: object || undefined,
    zone: zone || undefined,
    start: from ? localToIso(from, ref) : undefined,
    end: to ? localToIso(to, ref) : undefined,
    limit: PAGE,
    offset: page * PAGE,
  }
  const frames = useQuery({
    queryKey: [...missionKey(id), 'frames', q],
    queryFn: ({ signal }) => api.frames(id, q, signal),
    placeholderData: keepPreviousData,
  })
  const total = frames.data?.total ?? 0
  const active = [kw && `Text contains "${kw}"`, object && `Object: ${titleCase(object)}`, zone && `Zone: ${titleCase(zone)}`, from && `From ${from}`, to && `To ${to}`].filter(Boolean)
  const clear = () => {
    setKeyword('')
    setObject('')
    setZone('')
    setFrom('')
    setTo('')
  }
  const badTime = (from && !q.start) || (to && !q.end)

  return (
    <Panel title="Search the patrol" actions={<span className="text-xs text-muted"><span>{total} frames</span> match</span>}>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-3 py-2">
        <Field label="Text in description">
          <input className={inputCls} title="Matches the raw frame description text" value={keyword} maxLength={100} placeholder="e.g. truck, red jacket" onChange={(e) => setKeyword(e.target.value)} />
        </Field>
        <Field label="Object">
          <select className={inputCls} value={object} onChange={(e) => setObject(e.target.value)}>
            <option value="">Any</option>
            {OBJECTS.map((o) => (
              <option key={o} value={o}>
                {titleCase(o)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Zone">
          <select className={inputCls} value={zone} onChange={(e) => setZone(e.target.value)}>
            <option value="">Any</option>
            {ZONES.map((z) => (
              <option key={z} value={z}>
                {titleCase(z)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="From (HH:MM)">
          <input className={cx(inputCls, 'w-24 tabular-nums')} value={from} placeholder="HH:MM" onChange={(e) => setFrom(e.target.value)} />
        </Field>
        <Field label="To (HH:MM)">
          <input className={cx(inputCls, 'w-24 tabular-nums')} value={to} placeholder="HH:MM" onChange={(e) => setTo(e.target.value)} />
        </Field>
        <Button variant="ghost" onClick={clear} disabled={active.length === 0}>
          Clear filters
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-1 px-3 py-2 text-xs text-muted">
        {active.length ? active.map((a) => <Tag key={String(a)}>{a}</Tag>) : <span>Showing every processed frame, including ones where nothing was recognised.</span>}
        {badTime && <span className="text-sev-warn">Enter times as HH:MM on the patrol day, for example 11:55.</span>}
        <span className="ml-auto">These are frame counts. One visit spans many frames; see Visits and activity.</span>
      </div>
      {frames.isError && <ErrorNote error={frames.error} onRetry={() => frames.refetch()} />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] text-left text-sm">
          <thead className="text-xs text-muted">
            <tr className="border-b border-line">
              <th className="px-3 py-2 font-semibold">Time</th>
              <th className="px-3 py-2 font-semibold">What the frame describes</th>
              <th className="px-3 py-2 font-semibold">Drone</th>
              <th className="px-3 py-2 font-semibold">Frame</th>
            </tr>
          </thead>
          <tbody>
            {frames.data?.items.map((f) => (
              <tr key={f.frame_id} className="border-b border-line align-top hover:bg-panel-2">
                <td className="px-3 py-2">
                  <button
                    type="button"
                    aria-label={`Open frame ${f.frame_id} at ${fmtTime(f.captured_at, tz)}`}
                    className="flex items-center gap-2 text-left"
                    onClick={() => openDrawer({ kind: 'frame', id: f.frame_id })}
                  >
                    <img loading="lazy" src={api.frameImageUrl(id, f.frame_id)} alt="" className="h-9 w-16 shrink-0 border border-line object-cover" />
                    <span className="font-semibold tabular-nums text-primary hover:underline">{fmtTime(f.captured_at, tz)}</span>
                  </button>
                </td>
                <td className="max-w-md px-3 py-2">
                  {f.raw_description || <em className="text-muted">(no description)</em>}
                  {f.status !== 'accepted' && <span className="ml-1 text-xs text-sev-warn">({f.status})</span>}
                </td>
                <td className="px-3 py-2 text-xs text-muted">
                  {f.telemetry
                    ? `${f.telemetry.zone ? titleCase(f.telemetry.zone) : 'Zone unknown'}, battery ${f.telemetry.battery_percent ?? 'unknown'}%`
                    : 'Telemetry unknown'}
                </td>
                <td className="px-3 py-2 text-xs text-muted">{f.frame_id}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {frames.isLoading && <Skeleton className="m-3 h-24" />}
        {frames.isSuccess && total === 0 && (
          <Empty title="No frames match">{active.length ? 'Remove a filter to widen the search.' : 'Nothing replayed yet. Run the demo on the Overview first.'}</Empty>
        )}
        {frames.isSuccess && total === 0 && kw && OBJECTS.includes(kw.toLowerCase()) && (
          <div className="flex justify-center pb-4">
            <Button
              onClick={() => {
                setKeyword('')
                setObject(kw.toLowerCase())
              }}
            >
              Text search only matches descriptions. Search recognised objects: {titleCase(kw.toLowerCase())}
            </Button>
          </div>
        )}
      </div>
      {total > PAGE && (
        <div className="flex items-center gap-2 border-t border-line px-3 py-2 text-xs">
          <Button disabled={page === 0} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          <span className="tabular-nums text-muted">
            {page * PAGE + 1}–{Math.min((page + 1) * PAGE, total)} of {total}
          </span>
          <Button disabled={(page + 1) * PAGE >= total} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      )}
    </Panel>
  )
}

function EpisodesTable() {
  const { id, tz } = useMissionCtx()
  const openDrawer = useUi((s) => s.openDrawer)
  const events = useQuery({
    queryKey: [...missionKey(id), 'events', 'all'],
    queryFn: ({ signal }) => api.events(id, { limit: 100 }, signal),
  })
  const items = events.data?.items ?? []
  return (
    <Panel title="Visits and activity" actions={<span className="text-xs text-muted">{events.data?.total ?? 0} events</span>}>
      <p className="border-b border-line px-3 py-2 text-xs text-muted">
        Each row is one distinct event: an observed entry or exit, or one continuous episode of activity. A matching description does not prove the same vehicle or person returned.
      </p>
      {events.isError && <ErrorNote error={events.error} onRetry={() => events.refetch()} />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] text-left text-sm">
          <thead className="text-xs text-muted">
            <tr className="border-b border-line">
              <th className="px-3 py-2 font-semibold">Time</th>
              <th className="px-3 py-2 font-semibold">What</th>
              <th className="px-3 py-2 font-semibold">Where</th>
              <th className="px-3 py-2 font-semibold">Observed for</th>
              <th className="px-3 py-2 font-semibold">How it is known</th>
              <th className="px-3 py-2 font-semibold">First frame</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.event_id} className="border-b border-line hover:bg-panel-2">
                <td className="px-3 py-2 tabular-nums">
                  {fmtTime(e.started_at, tz)}
                  {e.ended_at ? ` to ${fmtTime(e.ended_at, tz)}` : ', still open'}
                </td>
                <td className="px-3 py-2">
                  {titleCase(e.kind)}: {[e.attributes.color, e.attributes.make, e.attributes.model, e.category].filter(Boolean).join(' ') || 'object'}
                </td>
                <td className="px-3 py-2">{titleCase(e.zone)}</td>
                <td className="px-3 py-2 tabular-nums">{Math.round(e.observed_span_s)} s</td>
                <td className="px-3 py-2 text-xs">{titleCase(e.provenance)}</td>
                <td className="px-3 py-2">
                  {e.frame_id && (
                    <button type="button" className="text-xs text-primary hover:underline" onClick={() => openDrawer({ kind: 'frame', id: e.frame_id ?? '' })}>
                      {e.frame_id}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {events.isLoading && <Skeleton className="m-3 h-24" />}
        {events.isSuccess && items.length === 0 && <Empty title="No events yet">Events appear as the replay processes frames. Run the demo on the Overview.</Empty>}
      </div>
    </Panel>
  )
}
