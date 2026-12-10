import { useQuery } from '@tanstack/react-query'
import { api } from '../../lib/api/client'
import { useMissionCtx } from '../mission/context'
import { missionKey } from '../mission/replay'

const SEV_BAR: Record<string, string> = {
  INFO: 'bg-sev-info',
  MEDIUM: 'bg-sev-warn',
  HIGH: 'bg-sev-high',
  CRITICAL: 'bg-sev-high',
}
export const sevBar = (s: string) => SEV_BAR[s] ?? 'bg-muted'

export function useAlertDetail(aid: string | null) {
  const { id } = useMissionCtx()
  return useQuery({
    queryKey: [...missionKey(id), 'alert', aid],
    queryFn: ({ signal }) => api.alert(id, aid ?? '', signal),
    enabled: !!aid,
  })
}
