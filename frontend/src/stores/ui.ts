// UI-only state (CLAUDE.md §7): never copies of server data.
import { create } from 'zustand'

export type Drawer = { kind: 'frame'; id: string } | { kind: 'alert'; id: string } | null
export type Speed = 0.5 | 1 | 2 | 4

interface UiState {
  /** null = follow the newest processed frame; otherwise index into the time-ordered frame index. */
  viewIndex: number | null
  playing: boolean
  speed: Speed
  batch: number
  drawer: Drawer
  spatialMode: '3d' | '2d'
  focusZone: string | null
  /** Bumped on reset or mission change: responses from an older epoch are dropped. */
  epoch: number
  /** Alert shown in the overview's detail panel (wide screens; narrow screens use the drawer). */
  selectedAlert: string | null
  setSelectedAlert: (id: string | null) => void
  /** One-shot filter for Search, set by the "Truck visits" demo path. */
  searchPreset: { object?: string } | null
  setSearchPreset: (p: { object?: string } | null) => void
  /** A replay request is in flight (one at a time, never overlapping). */
  stepping: boolean
  setStepping: (b: boolean) => void
  setViewIndex: (i: number | null) => void
  setPlaying: (p: boolean) => void
  setSpeed: (s: Speed) => void
  setBatch: (b: number) => void
  openDrawer: (d: Drawer) => void
  setSpatialMode: (m: '3d' | '2d') => void
  setFocusZone: (z: string | null) => void
  newEpoch: () => number
}

export const useUi = create<UiState>((set, get) => ({
  viewIndex: null,
  playing: false,
  speed: 1,
  batch: 5,
  drawer: null,
  spatialMode: '2d',
  focusZone: null,
  epoch: 0,
  stepping: false,
  selectedAlert: null,
  setSelectedAlert: (selectedAlert) => set({ selectedAlert }),
  searchPreset: null,
  setSearchPreset: (searchPreset) => set({ searchPreset }),
  setStepping: (stepping) => set({ stepping }),
  setViewIndex: (viewIndex) => set({ viewIndex }),
  setPlaying: (playing) => set({ playing }),
  setSpeed: (speed) => set({ speed }),
  setBatch: (batch) => set({ batch }),
  openDrawer: (drawer) => set({ drawer }),
  setSpatialMode: (spatialMode) => set({ spatialMode }),
  setFocusZone: (focusZone) => set({ focusZone }),
  newEpoch: () => {
    const epoch = get().epoch + 1
    set({ epoch, playing: false, viewIndex: null, drawer: null, focusZone: null, selectedAlert: null })
    return epoch
  },
}))
