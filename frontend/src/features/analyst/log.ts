// Conversation display per mission (UI state). The server keeps its own bounded turns for context;
// there is no endpoint to read them back, so the console keeps what it showed.
import { create } from 'zustand'
import type { AnalystResponse } from '../../lib/api/client'

export type Turn =
  | { kind: 'q'; id: string; text: string }
  | { kind: 'a'; id: string; res: AnalystResponse }
  | { kind: 'err'; id: string; question: string; message: string }

interface Log {
  turns: Record<string, Turn[]>
  push: (mission: string, t: Turn) => void
  clear: (mission: string) => void
}

export const useAnalystLog = create<Log>((set) => ({
  turns: {},
  push: (mission, t) => set((s) => ({ turns: { ...s.turns, [mission]: [...(s.turns[mission] ?? []), t] } })),
  clear: (mission) => set((s) => ({ turns: { ...s.turns, [mission]: [] } })),
}))
