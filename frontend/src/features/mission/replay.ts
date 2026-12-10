// Server state for the selected mission (TanStack Query) and the replay protocol:
// sequential steps with expected revision, epoch-guarded responses, reset that cannot be
// repopulated by a stale response. The backend is authoritative; this file never simulates.
import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { ApiError, api, type MissionSnapshot } from '../../lib/api/client'
import { useUi } from '../../stores/ui'
import { useAnalystLog } from '../analyst/log'

export const DEFAULT_SCENARIO = 'D9' // full night patrol: every alert rule fires once (D-037)
export const missionKey = (id: string) => ['mission', id] as const

/** Keys refreshed after a replay step. Frame details (immutable per frame) are kept. */
const DERIVED = new Set(['alerts', 'alert', 'events', 'spatial', 'frames', 'frameAt'])

export function invalidateDerived(qc: QueryClient, id: string) {
  return qc.invalidateQueries({
    queryKey: missionKey(id),
    predicate: (q) => DERIVED.has(String(q.queryKey[2])),
  })
}

/** Resolve ?m=: existing owned mission, or a fresh default one. A link to a mission this session does not
 * own (expired session, restarted server, another viewer's link) quietly starts a new mission. */
export function useBootstrap(urlMissionId: string | null) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: ['bootstrap', urlMissionId ?? 'new'],
    staleTime: Infinity,
    retry: false,
    queryFn: async ({ signal }) => {
      let snap: MissionSnapshot | null = null
      if (urlMissionId) {
        try {
          snap = await api.mission(urlMissionId, signal)
        } catch (e) {
          if (!(e instanceof ApiError && e.status === 404)) throw e
        }
      }
      snap ??= await api.createMission(DEFAULT_SCENARIO)
      const result = { missionId: snap.mission.mission_id }
      qc.setQueryData(missionKey(result.missionId), snap)
      // The URL is then rewritten to ?m=<new id>: seed that key so no refetch runs.
      qc.setQueryData(['bootstrap', result.missionId], result)
      return result
    },
  })
}

export function useSnapshot(id: string | null) {
  return useQuery({
    queryKey: missionKey(id ?? '-'),
    queryFn: ({ signal }) => api.mission(id ?? '', signal),
    enabled: !!id,
    staleTime: Infinity, // replaced only by replay responses (or an explicit refetch)
  })
}

function accept(qc: QueryClient, id: string, epoch: number, snap: MissionSnapshot): boolean {
  if (useUi.getState().epoch !== epoch) return false // reset or mission change happened meanwhile
  const cur = qc.getQueryData<MissionSnapshot>(missionKey(id))
  if (cur && cur.mission.revision > snap.mission.revision) return false
  qc.setQueryData(missionKey(id), snap)
  return true
}

let inflight: Promise<unknown> | null = null

/** One replay step (1..20 frames). Never overlaps another replay request. */
export async function stepMission(qc: QueryClient, id: string, frames: number): Promise<MissionSnapshot | null> {
  if (inflight) return null
  const ui = useUi.getState()
  const epoch = ui.epoch
  const snap = qc.getQueryData<MissionSnapshot>(missionKey(id))
  if (!snap || snap.done) return null
  ui.setStepping(true)
  const run = (async () => {
    try {
      const r = await api.step(id, snap.mission.revision, frames)
      if (!accept(qc, id, epoch, r.snapshot)) return null
      void invalidateDerived(qc, id)
      return r.snapshot
    } catch (e) {
      // 409 stale revision carries the current snapshot: adopt it, then surface the error.
      if (e instanceof ApiError && e.snapshot) accept(qc, id, epoch, e.snapshot)
      throw e
    } finally {
      inflight = null
      useUi.getState().setStepping(false)
    }
  })()
  inflight = run
  return run
}

/** Reset the caller's mission: stop play, drop the old epoch, wait for any step, then reset. */
export async function resetMission(qc: QueryClient, id: string): Promise<MissionSnapshot> {
  const epoch = useUi.getState().newEpoch()
  await inflight?.catch(() => undefined)
  await qc.cancelQueries({ queryKey: missionKey(id) })
  let rev = (await api.mission(id)).mission.revision
  let r
  try {
    r = await api.reset(id, rev)
  } catch (e) {
    if (!(e instanceof ApiError && e.snapshot)) throw e
    rev = e.snapshot.mission.revision // one retry with the server's current revision
    r = await api.reset(id, rev)
  }
  // Not removeQueries: mounted observers would stay attached to the removed queries and keep
  // showing pre-reset data. Write the snapshot in place; reset every derived query.
  // Frame details are dropped, not refetched: the viewed frame is not ingested yet after a reset.
  if (useUi.getState().epoch === epoch) qc.setQueryData(missionKey(id), r.snapshot)
  qc.removeQueries({ queryKey: missionKey(id), predicate: (q) => q.queryKey[2] === 'frame' })
  await qc.resetQueries({ queryKey: missionKey(id), predicate: (q) => q.queryKey.length > 2 })
  useAnalystLog.getState().clear(id) // the server cleared its analyst turns too
  return r.snapshot
}

/** Pause between frames during playback at 1x; divided by the selected speed. */
export const FRAME_MS = 800

/** Sequential play loop: awaits each step, stops on done or error; no timer survives unmount. */
export function usePlayLoop(id: string | null, onError: (e: unknown) => void) {
  const qc = useQueryClient()
  const playing = useUi((s) => s.playing)
  const speed = useUi((s) => s.speed)
  useEffect(() => {
    if (!playing || !id) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const tick = async () => {
      try {
        await stepMission(qc, id, 1)
        const cur = qc.getQueryData<MissionSnapshot>(missionKey(id))
        if (cancelled) return
        if (!cur || cur.done) {
          useUi.getState().setPlaying(false)
          return
        }
      } catch (e) {
        if (!cancelled) {
          useUi.getState().setPlaying(false)
          onError(e)
        }
        return
      }
      timer = setTimeout(tick, FRAME_MS / speed)
    }
    void tick()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [playing, speed, id, qc, onError])
}
