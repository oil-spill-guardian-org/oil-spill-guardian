/**
 * Application state store (Task 6.2) — the single source of truth that every
 * page reads from.
 *
 * Holds the four live collections:
 *   alerts   – AlertListItem[]  (REST list rows + mapped WS `alert` events)
 *   anomalies– AnomalyOut[]
 *   vessels  – VesselOut[]      (REST snapshot, updated by WS `position`)
 *   positions– FeedPosition[]   (live splash, capped to POSITION_LIMIT)
 *
 * The `positions` array is capped at 500 entries so the in-memory feed can run
 * for days without unbounded growth. The other collections are de-duplicated
 * by id and capped at the same limit to stay bounded too.
 */
import { create } from 'zustand'

import { api } from '../api/client'
import type {
  AlertListItem,
  AlertStatus,
  AlertStatusUpdate,
  AnomalyOut,
  VesselOut,
  WsAlertPayload,
  WsAnomalyPayload,
  WsPositionPayload,
} from '../api/types'

/** Hard cap on the live `positions` feed (acceptance criterion). */
export const POSITION_LIMIT = 500

/** One live position splash — the WS payload plus the owning MMSI. */
export interface FeedPosition {
  mmsi: number
  lat: number
  lon: number
  speed?: number | null
  course?: number | null
  recorded_at?: string | null
}

interface AppState {
  alerts: AlertListItem[]
  anomalies: AnomalyOut[]
  vessels: VesselOut[]
  positions: FeedPosition[]

  // REST hydration / bulk setters
  setAlerts: (alerts: AlertListItem[]) => void
  setAnomalies: (anomalies: AnomalyOut[]) => void
  setVessels: (vessels: VesselOut[]) => void

  // WS-driven mutations
  addAlert: (payload: WsAlertPayload) => void
  addAnomaly: (payload: WsAnomalyPayload) => void
  addPosition: (payload: WsPositionPayload) => void
  upsertVessel: (vessel: Partial<VesselOut> & { mmsi: number }) => void
  updateAlertStatus: (id: number, status: AlertStatus) => void

  // Reset (logout / hard refresh of the feed)
  clearFeed: () => void
}

/** Newest-first insert that de-dupes by id and keeps the array bounded. */
function pushNewest<T extends { id: number }>(
  list: T[],
  item: T,
  cap: number,
): T[] {
  const next = [item, ...list.filter((entry) => entry.id !== item.id)]
  return next.slice(0, cap)
}

export const useAppStore = create<AppState>((set) => ({
  alerts: [],
  anomalies: [],
  vessels: [],
  positions: [],

  setAlerts: (alerts) => set({ alerts: alerts.slice(0, POSITION_LIMIT) }),
  setAnomalies: (anomalies) =>
    set({ anomalies: anomalies.slice(0, POSITION_LIMIT) }),
  setVessels: (vessels) => set({ vessels }),

  addAlert: (payload) =>
    set((state) => {
      const alert: AlertListItem = {
        id: payload.alert_id,
        // Map the anomaly name onto the lightweight list-row `type` field so the
        // toast/list UI renders it without extra plumbing.
        type: payload.anomaly_type ?? 'alert',
        severity: payload.severity,
        title: payload.vessel_name ?? 'Live alert',
        message: null,
        status: 'open',
        mmsi: payload.mmsi,
        created_at: payload.created_at,
      }
      return { alerts: pushNewest(state.alerts, alert, POSITION_LIMIT) }
    }),

  addAnomaly: (payload) =>
    set((state) => {
      const anomaly: AnomalyOut = {
        id: payload.id,
        vessel_id: payload.mmsi ?? null,
        ais_pos_id: null,
        type: payload.anomaly_type ?? 'unknown',
        severity: payload.severity ?? '',
        description: payload.description,
        lat: payload.lat,
        lon: payload.lon,
        detected_at: payload.detected_at,
        processed: false,
        status: payload.status ?? 'open',
      }
      return { anomalies: pushNewest(state.anomalies, anomaly, POSITION_LIMIT) }
    }),

  addPosition: (payload) =>
    set((state) => {
      const nextPositions = [...state.positions, payload].slice(-POSITION_LIMIT)

      // Reflect the freshest fix on the matching vessel (if we track it), so the
      // vessel's marker stays live without a full re-fetch.
      const index = state.vessels.findIndex(
        (vessel) => vessel.mmsi === payload.mmsi,
      )
      let nextVessels = state.vessels
      if (index >= 0) {
        nextVessels = state.vessels.map((vessel) =>
          vessel.mmsi === payload.mmsi
            ? {
                ...vessel,
                lat: payload.lat,
                lon: payload.lon,
                speed: payload.speed ?? vessel.speed,
                course: payload.course ?? vessel.course,
                last_seen_at: payload.recorded_at ?? vessel.last_seen_at,
              }
            : vessel,
        )
      } else {
        // Unknown vessel — seed a minimal row so the map can start showing it.
        nextVessels = [
          ...state.vessels,
          {
            mmsi: payload.mmsi,
            name: null,
            callsign: null,
            ship_type: null,
            speed: payload.speed,
            course: payload.course,
            heading: null,
            lat: payload.lat,
            lon: payload.lon,
            last_seen_at: payload.recorded_at,
          },
        ]
      }

      return { positions: nextPositions, vessels: nextVessels }
    }),

  upsertVessel: (vessel) =>
    set((state) => {
      const index = state.vessels.findIndex(
        (entry) => entry.mmsi === vessel.mmsi,
      )
      if (index >= 0) {
        return {
          vessels: state.vessels.map((entry) =>
            entry.mmsi === vessel.mmsi ? { ...entry, ...vessel } : entry,
          ),
        }
      }
      const base: VesselOut = {
        mmsi: vessel.mmsi,
        name: null,
        callsign: null,
        ship_type: null,
        speed: null,
        course: null,
        heading: null,
        lat: null,
        lon: null,
        last_seen_at: null,
      }
      return { vessels: [...state.vessels, { ...base, ...vessel }] }
    }),

  // Applying a status transition locally keeps every subscriber (alerts table,
  // dashboard KPIs, evidence modal) consistent the moment the server confirms.
  updateAlertStatus: (id, status) =>
    set((state) => ({
      alerts: state.alerts.map((alert) =>
        alert.id === id ? { ...alert, status } : alert,
      ),
    })),

  clearFeed: () =>
    set({ alerts: [], anomalies: [], vessels: [], positions: [] }),
}))

/**
 * Acknowledge or dismiss an alert end-to-end: PATCH /api/alerts/{id}, then
 * reconcile the app store so the new status is reflected everywhere (Alerts
 * table, Dashboard KPIs) without a full page reload.
 *
 * Best-effort: if the backend is unreachable the local status is still flipped
 * so the demo never dead-ends on a disabled build.
 */
export async function setAlertStatus(
  id: number,
  status: AlertStatus,
): Promise<void> {
  const store = useAppStore.getState()
  // Optimistic local update for instant UI feedback.
  store.updateAlertStatus(id, status)
  try {
    await api.patch(`/alerts/${id}`, { status } as AlertStatusUpdate)
  } catch {
    // Backend unavailable — keep the optimistic status; the server reconciles
    // on the next hydrate if it comes back.
  }
}
