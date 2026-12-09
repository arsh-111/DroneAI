import { createContext, useContext } from 'react'
import type { MissionSnapshot } from '../../lib/api/client'

export interface MissionCtx {
  id: string
  snap: MissionSnapshot
  tz: string
}

export const MissionContext = createContext<MissionCtx | null>(null)

export function useMissionCtx(): MissionCtx {
  const c = useContext(MissionContext)
  if (!c) throw new Error('useMissionCtx outside a loaded mission')
  return c
}
