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
  'rounded px-2.5 py-1 text-[13px] text-muted data-[state=active]:bg-primary/15 data-[state=active]:text-primary'

export function ExplorerView() {
  return (
    <Tabs.Root defaultValue="frames" className="flex flex-col gap-3">
      <Tabs.List aria-label="Index views" className="flex gap-1">
        <Tabs.Trigger value="frames" className={tabCls}>
          Frames
        </Tabs.Trigger>
        <Tabs.Trigger value="episodes" className={tabCls}>
          Episodes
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
  const [object, setObject] = useState('')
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
  const active = [kw && `keyword "${kw}"`, object && `object ${object}`, zone && `zone ${zone}`, from && `from ${from}`, to && `to ${to}`].filter(Boolean)
  const clear = () => {
    setKeyword('')
    setObject('')
    setZone('')
    setFrom('')
    setTo('')
  }
  const badTime = (from && !q.start) || (to && !q.end)

  return (
    <Panel title="Frame index" actions={<Tag>{total} frames</Tag>}>
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-3 py-2">
        <Field label="Keyword">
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
        <Field label="From (HH:MM, local)">
          <input className={cx(inputCls, 'w-24 font-mono')} value={from} placeholder="11:55" onChange={(e) => setFrom(e.target.value)} />
        </Field>
        <Field label="To (HH:MM, local)">
          <input className={cx(inputCls, 'w-24 font-mono')} value={to} placeholder="12:10" onChange={(e) => setTo(e.target.value)} />
        </Field>
        <Button variant="ghost" onClick={clear} disabled={active.length === 0}>
          Reset
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-1 px-3 py-2 text-xs text-muted">
        {active.length ? active.map((a) => <Tag key={String(a)}>{a}</Tag>) : <span>All processed frames (accepted, late and failed extraction).</span>}
        {badTime && <span className="text-sev-warn">Times must be HH:MM on the mission day.</span>}
        <span className="ml-auto">Counts are frames, not observations or distinct visits (see Episodes).</span>
      </div>
      {frames.isError && <ErrorNote error={frames.error} onRetry={() => frames.refetch()} />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-left text-[13px]">
          <thead className="text-xs text-muted">
            <tr className="border-b border-line">
              <th className="px-3 py-2 font-medium">Frame</th>
              <th className="px-3 py-2 font-medium">Time</th>
              <th className="px-3 py-2 font-medium">Description</th>
              <th className="px-3 py-2 font-medium">Status</th>
              <th className="px-3 py-2 font-medium">Drone telemetry (zone · battery)</th>
            </tr>
          </thead>
          <tbody>
            {frames.data?.items.map((f) => (
              <tr key={f.frame_id} className="border-b border-line/60 align-top hover:bg-panel-2">
                <td className="px-3 py-2">
                  <button type="button" className="flex items-center gap-2 text-left" onClick={() => openDrawer({ kind: 'frame', id: f.frame_id })}>
                    <img
                      loading="lazy"
                      src={api.frameImageUrl(id, f.frame_id)}
                      alt=""
                      className="h-9 w-16 shrink-0 rounded border border-line object-cover"
                    />
                    <span className="font-mono text-xs text-primary hover:underline">{f.frame_id}</span>
                  </button>
                </td>
                <td className="px-3 py-2 font-mono text-xs">{fmtTime(f.captured_at, tz)}</td>
                <td className="max-w-md px-3 py-2">{f.raw_description || <em className="text-muted">(empty)</em>}</td>
                <td className="px-3 py-2">
                  <Tag className={f.status === 'accepted' ? '' : 'text-sev-warn'}>{f.status}</Tag>
                </td>
                <td className="px-3 py-2 font-mono text-xs text-muted">
                  {f.telemetry ? `${f.telemetry.zone ?? '?'} · ${f.telemetry.battery_percent ?? '?'}%` : 'unknown'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {frames.isLoading && <Skeleton className="m-3 h-24" />}
        {frames.isSuccess && total === 0 && (
          <Empty title="No frames match">{active.length ? 'Try fewer filters.' : 'Process frames on the Overview first.'}</Empty>
        )}
        {frames.isSuccess && total === 0 && kw && OBJECTS.includes(kw.toLowerCase()) && (
          <div className="flex justify-center pb-4">
            <Button
              onClick={() => {
                setKeyword('')
                setObject(kw.toLowerCase())
              }}
            >
              Keyword matches description text only. Search extracted objects: {titleCase(kw.toLowerCase())}
            </Button>
          </div>
        )}
      </div>
      {total > PAGE && (
        <div className="flex items-center gap-2 border-t border-line px-3 py-2 text-xs">
          <Button disabled={page === 0} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          <span className="font-mono text-muted">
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
    <Panel title="Activity episodes and observed entries/exits" actions={<Tag>{events.data?.total ?? 0} events</Tag>}>
      {events.isError && <ErrorNote error={events.error} onRetry={() => events.refetch()} />}
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px] text-left text-[13px]">
          <thead className="text-xs text-muted">
            <tr className="border-b border-line">
              <th className="px-3 py-2 font-medium">Event</th>
              <th className="px-3 py-2 font-medium">Kind</th>
              <th className="px-3 py-2 font-medium">Object</th>
              <th className="px-3 py-2 font-medium">Zone</th>
              <th className="px-3 py-2 font-medium">Start → end</th>
              <th className="px-3 py-2 font-medium">Observed span</th>
              <th className="px-3 py-2 font-medium">Provenance</th>
              <th className="px-3 py-2 font-medium">Frame</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.event_id} className="border-b border-line/60 hover:bg-panel-2">
                <td className="px-3 py-2 font-mono text-xs">{e.event_id}</td>
                <td className="px-3 py-2">{e.kind}</td>
                <td className="px-3 py-2">
                  {[e.attributes.color, e.attributes.make, e.attributes.model, e.category].filter(Boolean).join(' ') || '—'}
                  {e.track_id && <span className="ml-1 font-mono text-xs text-muted">{e.track_id}</span>}
                </td>
                <td className="px-3 py-2">{titleCase(e.zone)}</td>
                <td className="px-3 py-2 font-mono text-xs">
                  {fmtTime(e.started_at, tz)} → {e.ended_at ? fmtTime(e.ended_at, tz) : 'open'}
                </td>
                <td className="px-3 py-2 font-mono text-xs">{Math.round(e.observed_span_s)} s</td>
                <td className="px-3 py-2 text-xs">{e.provenance}</td>
                <td className="px-3 py-2">
                  {e.frame_id && (
                    <button type="button" className="font-mono text-xs text-primary hover:underline" onClick={() => openDrawer({ kind: 'frame', id: e.frame_id ?? '' })}>
                      {e.frame_id}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {events.isLoading && <Skeleton className="m-3 h-24" />}
        {events.isSuccess && items.length === 0 && <Empty title="No episodes yet">Episodes appear as frames are processed.</Empty>}
      </div>
    </Panel>
  )
}
