import { useQueryClient } from '@tanstack/react-query'
import { Play, Truck } from 'lucide-react'
import { useState } from 'react'
import { Button, ErrorNote } from '../../components/ui'
import { useMissionCtx } from './context'
import { runDemo, runTruckVisits } from './demo'

const STEPS = [
  'Run demo replays a full night patrol, where every alert type fires once, and opens the first alert.',
  'Read why it fired and check the evidence frames behind it.',
  'Use Truck visits to replay a day patrol, then search its truck sightings.',
  'Ask the analyst about the patrol; every answer cites its frames.',
  'Reset the replay to start again. Other viewers are not affected.',
]

export type DemoRun = 'demo' | 'truck' | null

/** Shown while the mission has no processed frames, and while a demo run is replaying. The run
 * state lives in Overview so this panel stays up (with its progress line) during the run. */
export function Welcome({ running, setRunning }: { running: DemoRun; setRunning: (r: DemoRun) => void }) {
  const qc = useQueryClient()
  const { snap } = useMissionCtx()
  const [error, setError] = useState<unknown>(null)
  const go = async (which: 'demo' | 'truck') => {
    setRunning(which)
    setError(null)
    try {
      await (which === 'demo' ? runDemo : runTruckVisits)(qc, snap)
    } catch (e) {
      setError(e)
    } finally {
      setRunning(null)
    }
  }
  return (
    <section aria-labelledby="welcome-title" className="border border-line bg-panel px-4 py-4 sm:px-5">
      <h1 id="welcome-title" className="font-display text-2xl font-semibold">
        Review a simulated drone patrol
      </h1>
      <p className="mt-2 max-w-[68ch] text-muted">
        SentinelAI replays a drone's patrol of a synthetic property and raises an alert when a configured security rule fires.
        Run the demo to reach the first alert and see the evidence behind it.
      </p>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button variant="primary" onClick={() => go('demo')} disabled={running !== null}>
          <Play size={15} aria-hidden /> {running === 'demo' ? 'Running demo…' : 'Run demo'}
        </Button>
        <Button onClick={() => go('truck')} disabled={running !== null}>
          <Truck size={15} aria-hidden /> {running === 'truck' ? 'Replaying truck visits…' : 'Truck visits (D2)'}
        </Button>
        {running && (
          <span role="status" className="text-xs text-muted">
            Processed {snap.counters.frames_accepted + snap.counters.frames_late} of {snap.frames_total} frames
          </span>
        )}
      </div>
      {error != null && (
        <div className="mt-3">
          <ErrorNote error={error} onRetry={() => setError(null)} />
        </div>
      )}
      <ol className="mt-4 max-w-[72ch] list-decimal space-y-1 pl-5 text-sm">
        {STEPS.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ol>
    </section>
  )
}
