import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ErrorNote, Panel, Skeleton } from '../../components/ui'
import { api } from '../../lib/api/client'
import { useMissionCtx } from '../mission/context'
import { useViewedFrame } from '../mission/hooks'
import { missionKey } from '../mission/replay'
import { SvgProperty } from './SvgProperty'

/** Spatial snapshot at the inspection cursor (or the watermark when following live). */
export function useSpatial() {
  const { id } = useMissionCtx()
  const { viewIndex, detail } = useViewedFrame()
  const at = viewIndex === null ? null : (detail.data?.frame.captured_at ?? null)
  return useQuery({
    queryKey: [...missionKey(id), 'spatial', at],
    queryFn: ({ signal }) => api.spatial(id, at, signal),
    placeholderData: keepPreviousData,
  })
}

export function SpatialWorkspace() {
  const { tz } = useMissionCtx()
  const q = useSpatial()
  return (
    <Panel title="Property map">
      <div className="p-3">
        {q.isLoading && <Skeleton className="aspect-[16/10] w-full" />}
        {q.isError && <ErrorNote error={q.error} onRetry={() => q.refetch()} />}
        {q.data && <SvgProperty data={q.data} tz={tz} />}
      </div>
    </Panel>
  )
}
