// "Run demo" and "Truck visits (D2)": ordinary replay steps through the same protocol as the
// toolbar (stepMission), so every value shown afterwards is server data. Nothing is scripted.
import type { QueryClient } from '@tanstack/react-query'
import { navigate } from '../../app/router'
import { api, type MissionSnapshot } from '../../lib/api/client'
import { useUi } from '../../stores/ui'
import { FRAME_MS, missionKey, stepMission } from './replay'

export const DEMO_SCENARIO = 'D9'
export const TRUCK_SCENARIO = 'D2'

/** Reuse the current mission when it is the wanted scenario, otherwise create one and open it. */
async function missionFor(qc: QueryClient, snap: MissionSnapshot, scenario: string): Promise<MissionSnapshot> {
  if (snap.mission.scenario_id === scenario) return snap
  const s = await api.createMission(scenario)
  useUi.getState().newEpoch()
  qc.setQueryData(missionKey(s.mission.mission_id), s)
  navigate('overview', s.mission.mission_id)
  return s
}

/** Frame-by-frame at the same pace as the Play button (FRAME_MS / selected speed), so the run can be watched. */
async function playThrough(qc: QueryClient, s: MissionSnapshot) {
  const epoch = useUi.getState().epoch
  let cur = s
  while (!cur.done) {
    const next = await stepMission(qc, cur.mission.mission_id, 1)
    if (!next || useUi.getState().epoch !== epoch) break // another replay request, a reset or a mission change
    cur = next
    if (!cur.done) await new Promise((r) => setTimeout(r, FRAME_MS / useUi.getState().speed))
    if (useUi.getState().epoch !== epoch) break
  }
  return cur
}

/** Replay all of D9 (every alert rule fires once), then open the earliest alert's evidence. */
export async function runDemo(qc: QueryClient, snap: MissionSnapshot): Promise<void> {
  const s = await playThrough(qc, await missionFor(qc, snap, DEMO_SCENARIO))
  const id = s.mission.mission_id
  const page = await api.alerts(id, { limit: 100 })
  const first = [...page.items].sort((a, b) => Date.parse(a.event_time) - Date.parse(b.event_time))[0]
  if (first && s.done) useUi.getState().openDrawer({ kind: 'alert', id: first.alert_id })
}

/** Replay all of D2 (two truck visits), then open Search. */
export async function runTruckVisits(qc: QueryClient, snap: MissionSnapshot): Promise<void> {
  const s = await playThrough(qc, await missionFor(qc, snap, TRUCK_SCENARIO))
  if (s.done) navigate('frames', s.mission.mission_id) // interrupted runs stay where the operator is
}
