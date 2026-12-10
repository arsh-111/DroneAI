// "Run demo" and "Truck visits (D2)": ordinary replay steps through the same protocol as the
// toolbar (stepMission), so every value shown afterwards is server data. Nothing is scripted.
import type { QueryClient } from '@tanstack/react-query'
import { navigate } from '../../app/router'
import { api, type MissionSnapshot } from '../../lib/api/client'
import { useUi } from '../../stores/ui'
import { openAlert } from '../incidents/openAlert'
import { missionKey, stepMission } from './replay'

export const DEMO_SCENARIO = 'D3'
export const TRUCK_SCENARIO = 'D2'
const BATCH = 5 // small steps so the replay stops close to the first alert

/** Reuse the current mission when it is the wanted scenario, otherwise create one and open it. */
async function missionFor(qc: QueryClient, snap: MissionSnapshot, scenario: string): Promise<MissionSnapshot> {
  if (snap.mission.scenario_id === scenario) return snap
  const s = await api.createMission(scenario)
  useUi.getState().newEpoch()
  qc.setQueryData(missionKey(s.mission.mission_id), s)
  navigate('overview', s.mission.mission_id)
  return s
}

async function stepUntil(qc: QueryClient, s: MissionSnapshot, stop: (s: MissionSnapshot) => boolean, batch: number) {
  let cur = s
  while (!cur.done && !stop(cur)) {
    const next = await stepMission(qc, cur.mission.mission_id, batch)
    if (!next) break // another replay request is running, or a reset/mission change happened
    cur = next
  }
  return cur
}

/** Replay D3 until the first alert exists, then open that alert's evidence. */
export async function runDemo(qc: QueryClient, snap: MissionSnapshot): Promise<void> {
  const s = await stepUntil(qc, await missionFor(qc, snap, DEMO_SCENARIO), (c) => c.alerts_total > 0, BATCH)
  const id = s.mission.mission_id
  const page = await api.alerts(id, { limit: 100 })
  const first = [...page.items].sort((a, b) => Date.parse(a.event_time) - Date.parse(b.event_time))[0]
  if (first) openAlert(first.alert_id, true)
}

/** Replay all of D2 (two truck visits), then open Search. */
export async function runTruckVisits(qc: QueryClient, snap: MissionSnapshot): Promise<void> {
  const s = await stepUntil(qc, await missionFor(qc, snap, TRUCK_SCENARIO), () => false, 20)
  useUi.getState().setSearchPreset({ object: 'truck' })
  navigate('frames', s.mission.mission_id)
}
