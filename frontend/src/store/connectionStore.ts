/**
 * Connection status store — Task 6.1 placeholder.
 *
 * NOTE: Task 6.2 owns the real WebSocket layer. Until that lands this store
 * exposes the exact status surface the Navbar needs so the app chrome is
 * already wired when the live feed arrives:
 *
 *   live      → green dot  (WS feed connected)
 *   replaying → amber dot  (historical playback running)
 *   offline   → red dot    (no data feed)
 *
 * Task 6.2 should adopt this same store (or replace its implementation while
 * keeping the `status` + `setStatus` contract) so the shell needs zero changes.
 */
import { create } from 'zustand'

export type ConnectionStatus = 'live' | 'replaying' | 'offline'

interface ConnectionState {
  status: ConnectionStatus
  setStatus: (status: ConnectionStatus) => void
}

export const useConnectionStore = create<ConnectionState>((set) => ({
  status: 'live',
  setStatus: (status) => set({ status }),
}))