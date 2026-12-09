import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api/client'
import { useUi } from '../../stores/ui'
import { useMissionCtx } from './context'
import { missionKey } from './replay'

/** Frame shown in the viewport: the newest processed one, or the inspected index (cursor). */
export function useViewedFrame() {
  const { id, snap } = useMissionCtx()
  const viewIndex = useUi((s) => s.viewIndex)
  const count = useQuery({
    queryKey: [...missionKey(id), 'frames', 'count'],
    queryFn: ({ signal }) => api.frames(id, { limit: 1 }, signal),
  })
  const at = useQuery({
    queryKey: [...missionKey(id), 'frameAt', viewIndex],
    queryFn: ({ signal }) => api.frames(id, { limit: 1, offset: viewIndex ?? 0 }, signal),
    enabled: viewIndex !== null,
    placeholderData: keepPreviousData,
  })
  const fid = viewIndex === null ? snap.latest_frame_id : (at.data?.items[0]?.frame_id ?? null)
  const detail = useFrameDetail(fid)
  return { fid, total: count.data?.total ?? 0, viewIndex, detail }
}

/** Frame detail is immutable once ingested: cached for the session. */
export function useFrameDetail(fid: string | null) {
  const { id } = useMissionCtx()
  return useQuery({
    queryKey: [...missionKey(id), 'frame', fid],
    queryFn: ({ signal }) => api.frame(id, fid ?? '', signal),
    enabled: !!fid,
    staleTime: Infinity,
  })
}

/** All alerts of the mission (demo scale: a handful), newest first. */
export function useAlerts(filters: Record<string, string | undefined> = {}) {
  const { id } = useMissionCtx()
  return useQuery({
    queryKey: [...missionKey(id), 'alerts', filters],
    queryFn: async ({ signal }) => {
      const page = await api.alerts(id, { ...filters, limit: 100 }, signal)
      return { ...page, items: [...page.items].sort((a, b) => Date.parse(b.event_time) - Date.parse(a.event_time)) }
    },
    placeholderData: keepPreviousData,
  })
}
