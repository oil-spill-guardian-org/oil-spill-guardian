/**
 * Frontend type mirror of the backend Pydantic schemas (Task 5.1) and the
 * live WebSocket contract (Task 6.1 / 6.2).
 *
 * Keep these FIELD-FOR-FIELD in sync with:
 *   backend/app/schemas/{alerts,anomaly,vessels,spills,stats,auth,settings}.py
 *   backend/app/ws/manager.py          (event payload envelopes)
 *
 * Pydantic `datetime` values are serialized to ISO-8601 strings over JSON, so
 * every `datetime` above becomes a `string | null` here.
 */

// ---------------------------------------------------------------------------
// Auth (backend/app/schemas/auth.py)
// ---------------------------------------------------------------------------

export interface LoginRequest {
  username: string
  password: string
}

export interface TokenOut {
  token: string
}

// ---------------------------------------------------------------------------
// Alerts (backend/app/schemas/alerts.py)
// ---------------------------------------------------------------------------

export type AlertStatus = 'acknowledged' | 'dismissed'

export interface AlertStatusUpdate {
  status: AlertStatus
}

export interface VesselRef {
  mmsi: number | null
  name: string | null
}

export interface LocationRef {
  lat: number | null
  lon: number | null
}

/** Enriched alert shape returned by PATCH /api/alerts/{id}. */
export interface AlertOut {
  id: number
  vessel: VesselRef | null
  anomaly_type: string | null
  spill_confidence: number | null
  severity: string | null
  location: LocationRef | null
  sar_scene_id: number | null
  created_at: string | null
  status: string
}

/**
 * Lightweight row returned by GET /api/alerts and GET /api/alerts/open —
 * the live "toast/list" contract the frontend renders.
 */
export interface AlertListItem {
  id: number
  type: string
  severity: string | null
  title: string
  message: string | null
  status: string
  mmsi?: number | null
  anomaly_id?: number | null
  spill_detection_id?: number | null
  created_at: string | null
}

// ---------------------------------------------------------------------------
// Anomalies (backend/app/schemas/anomaly.py)
// ---------------------------------------------------------------------------

export interface AnomalyOut {
  id: number
  vessel_id: number | null
  ais_pos_id: number | null
  type: string
  severity: string
  description: string | null
  lat: number | null
  lon: number | null
  detected_at: string | null
  processed: boolean
  status: string
}

export interface AnomalyRunReport {
  vessels_scanned: number
  positions_processed: number
  detected: AnomalyOut[]
  duplicates_suppressed: number
}

export interface AnomalyThresholds {
  stop_speed_kn: number
  sudden_stop_min_prior_speed_kn: number
  speed_drop_fraction: number
  speed_drop_window_min: number
  speed_drop_min_speed_kn: number
  heading_change_deg: number
  heading_change_window_min: number
  heading_change_min_speed_kn: number
  gone_dark_gap_min: number
  gone_dark_offset_km: number
  dedup_cooldown_min: number
}

// ---------------------------------------------------------------------------
// Vessels + positions (backend/app/schemas/vessels.py)
// ---------------------------------------------------------------------------

export interface VesselOut {
  mmsi: number
  name: string | null
  callsign: string | null
  ship_type: number | null
  speed: number | null
  course: number | null
  heading: number | null
  lat: number | null
  lon: number | null
  last_seen_at: string | null
}

/** One track point from GET /api/vessels/{mmsi}/track (oldest first). */
export interface PositionOut {
  lat: number
  lon: number
  speed: number | null
  course: number | null
  heading: number | null
  recorded_at: string | null
}


// ---------------------------------------------------------------------------
// Spill detections (backend/app/schemas/spills.py)
// ---------------------------------------------------------------------------

export interface SpillOut {
  id: number
  source: string | null
  sar_scene_id: number | null
  lat: number | null
  lon: number | null
  confidence: number | null
  area_m2: number | null
  detected_at: string | null
  status: string
}

// ---------------------------------------------------------------------------
// Stats (backend/app/schemas/stats.py)
// ---------------------------------------------------------------------------

export interface DayCount {
  date: string
  count: number
}

export interface RegionCount {
  region: string
  count: number
}

export interface HistogramBin {
  bin: string
  count: number
}

export interface SeverityCount {
  severity: string | null
  count: number
}

export interface StatsOut {
  anomalies_per_day: DayCount[]
  spills_by_region: RegionCount[]
  confidence_histogram?: HistogramBin[]
  alerts_by_severity?: SeverityCount[]
}

// ---------------------------------------------------------------------------
// Settings (backend/app/schemas/settings.py)
// ---------------------------------------------------------------------------

export interface SettingsOut {
  anomaly_rules: Record<string, number>
  confidence_cutoff: number
  // Demo replay transport (Task 6.7) — the Timeline page writes these and the
  // backend replay script reads them live from app_settings.
  replay_speed: number
  replay_paused: boolean
}

export interface SettingsUpdate {
  anomaly_rules?: Record<string, number> | null
  confidence_cutoff?: number | null
  replay_speed?: number | null
  replay_paused?: boolean | null
}


// ---------------------------------------------------------------------------
// WebSocket live feed (backend/app/ws/manager.py)
//
// Every message is wrapped as { event, payload }. Payload shapes:
//   alert    -> WsAlertPayload
//   anomaly  -> WsAnomalyPayload
//   position -> WsPositionPayload
//   connected-> { id: number }
//   ping     -> {}
// ---------------------------------------------------------------------------

export type WsEventName =
  | 'connected'
  | 'alert'
  | 'anomaly'
  | 'position'
  | 'ping'

export interface WsAlertPayload {
  alert_id: number
  mmsi: number | null
  vessel_name: string | null
  severity: string | null
  confidence: number | null
  lat: number | null
  lon: number | null
  anomaly_type: string | null
  created_at: string | null
}

export interface WsAnomalyPayload {
  id: number
  mmsi: number | null
  anomaly_type: string | null
  severity: string | null
  description: string | null
  lat: number | null
  lon: number | null
  detected_at: string | null
  status: string
}

export interface WsPositionPayload {
  mmsi: number
  lat: number
  lon: number
  speed: number | null
  course: number | null
  recorded_at: string | null
}

export interface WsMessage {
  event: WsEventName
  payload: unknown
}

