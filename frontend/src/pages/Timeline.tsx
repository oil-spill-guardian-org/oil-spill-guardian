/**
 * Event Timeline (Task 6.8 + 6.7) — chronological replay of real monitoring
 * events with presenter transport controls.
 *
 * The backend has no single "feed" endpoint, so this page merges the real
 * sources and sorts them newest-first into one strip:
 *
 *   position -> /api/vessels (latest fix per vessel)
 *   anomaly  -> /api/anomalies
 *   sar      -> /api/scenes (scene acquisitions)
 *   spill    -> /api/spills
 *   alert    -> /api/alerts
 *
 * Everything shown is backend data — there is no mock feed here. Events that
 * carry no parseable timestamp are dropped (they cannot be placed in time),
 * and each kind can be filtered via the chips.
 *
 * Demo transport (Task 6.7):
 *   * Play/Pause + 1x/2x/4x/8x controls write REPLAY_SPEED / REPLAY_PAUSED to
 *     app_settings (via the Task 5.1 settings API); the Task 7.1 replay
 *     script reads them live, so pause genuinely freezes the feed and the
 *     speed buttons change the real cadence.
 *   * While playing, the page re-polls the sources on an interval scaled by
 *     the speed so the strip/map track the replay as it writes rows. Paused
 *     means no polling — the map and feed freeze together.
 *   * The scrub bar lays the events out oldest→newest; anomaly (amber) and
 *     SAR (teal) ticks mark the moments worth narrating.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import EmptyState from '../components/EmptyState'
import ErrorToast from '../components/ErrorToast'
import MapPanel from '../components/MapPanel'
import type { SceneEntry } from '../components/MapPanel'
import AlertCard from '../components/AlertCard'
import { api } from '../api/client'
import { useTimelineControl, REPLAY_SPEEDS } from '../hooks/useTimelineControl'
import type {
  AlertListItem,
  AnomalyOut,
  SpillOut,
  VesselOut,
} from '../api/types'

type EventKind = 'position' | 'anomaly' | 'sar' | 'spill' | 'alert'

interface TimelineEvent {
  id: string
  kind: EventKind
  /** ISO timestamp — null events are filtered out before rendering. */
  time: string
  title: string
  meta: string
  severity?: string | null
}

interface ScenesResponse {
  count?: number
  scenes?: SceneEntry[]
}

/** Base poll cadence at 1x — scaled by the active replay speed. */
const POLL_BASE_MS = 4000

function parseTime(iso: string | null | undefined): number | null {
  if (!iso) return null
  const t = new Date(iso).getTime()
  return Number.isNaN(t) ? null : t
}

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function formatDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString([], { month: 'short', day: '2-digit' })
}

function humanize(slug: string): string {
  return slug
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

function coords(lat: number | null | undefined, lon: number | null | undefined): string {
  if (lat == null || lon == null) return 'location unknown'
  return `${lat.toFixed(3)}, ${lon.toFixed(3)}`
}

function confidenceSeverity(confidence: number | null | undefined): string {
  if (confidence == null) return 'low'
  if (confidence >= 0.8) return 'high'
  if (confidence >= 0.6) return 'med'
  return 'low'
}

const KIND_DOT: Record<EventKind, string> = {
  position: 'bg-cyan-400',
  anomaly: 'bg-amber-400',
  sar: 'bg-teal-500',
  spill: 'bg-red-500',
  alert: 'bg-red-500',
}

const KIND_LABEL: Record<EventKind, string> = {
  position: 'Position',
  anomaly: 'Anomaly',
  sar: 'SAR',
  spill: 'Spill',
  alert: 'Alert',
}

function severityKey(value: string | null | undefined): string {
  const key = (value ?? '').toLowerCase()
  if (key === 'high' || key === 'critical') return 'severity-high'
  if (key === 'med' || key === 'medium') return 'severity-med'
  return 'severity-low'
}

function Timeline() {
  const { speed, paused, togglePause, setSpeed } = useTimelineControl()

  const [events, setEvents] = useState<TimelineEvent[]>([])
  const [vessels, setVessels] = useState<VesselOut[]>([])
  const [anomalies, setAnomalies] = useState<AnomalyOut[]>([])
  const [alerts, setAlerts] = useState<AlertListItem[]>([])
  const [spills, setSpills] = useState<SpillOut[]>([])
  const [scenes, setScenes] = useState<SceneEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [filter, setFilter] = useState<EventKind | 'all'>('all')
  const [selectedMmsi, setSelectedMmsi] = useState<number | null>(null)
  const [scrubIndex, setScrubIndex] = useState<number | null>(null)

  const load = useCallback(async (opts?: { silent?: boolean }) => {
    const silent = opts?.silent ?? false
    if (!silent) {
      setLoading(true)
      setError(false)
    }

    const [vesselsRes, anomaliesRes, alertsRes, spillsRes, scenesRes] =
      await Promise.allSettled([
        api.get<VesselOut[]>('/vessels'),
        api.get<AnomalyOut[]>('/anomalies', { params: { limit: 100 } }),
        api.get<AlertListItem[]>('/alerts', { params: { limit: 100 } }),
        api.get<SpillOut[]>('/spills', { params: { limit: 100 } }),
        api.get<ScenesResponse>('/scenes'),
      ])

    const vessels: VesselOut[] =
      vesselsRes.status === 'fulfilled' && Array.isArray(vesselsRes.value.data)
        ? vesselsRes.value.data
        : []
    const anomalies: AnomalyOut[] =
      anomaliesRes.status === 'fulfilled' && Array.isArray(anomaliesRes.value.data)
        ? anomaliesRes.value.data
        : []
    const alerts: AlertListItem[] =
      alertsRes.status === 'fulfilled' && Array.isArray(alertsRes.value.data)
        ? alertsRes.value.data
        : []
    const spills: SpillOut[] =
      spillsRes.status === 'fulfilled' && Array.isArray(spillsRes.value.data)
        ? spillsRes.value.data
        : []
    const scenes: SceneEntry[] =
      scenesRes.status === 'fulfilled' ? scenesRes.value.data?.scenes ?? [] : []

    const collected: TimelineEvent[] = []

    for (const vessel of vessels) {
      if (parseTime(vessel.last_seen_at) == null) continue
      collected.push({
        id: `position:${vessel.mmsi}`,
        kind: 'position',
        time: vessel.last_seen_at as string,
        title: `${vessel.name ?? `MMSI ${vessel.mmsi}`} — position update`,
        meta: `${coords(vessel.lat, vessel.lon)} · ${vessel.speed != null ? `${vessel.speed.toFixed(1)} kn` : 'speed unknown'}`,
        severity: 'low',
      })
    }

    for (const anomaly of anomalies) {
      if (parseTime(anomaly.detected_at) == null) continue
      collected.push({
        id: `anomaly:${anomaly.id}`,
        kind: 'anomaly',
        time: anomaly.detected_at as string,
        title: humanize(anomaly.type),
        meta: anomaly.description ?? `vessel MMSI ${anomaly.vessel_id ?? '—'}`,
        severity: anomaly.severity,
      })
    }

    for (const scene of scenes) {
      if (parseTime(scene.acquisition_time) == null) continue
      collected.push({
        id: `sar:${scene.id}`,
        kind: 'sar',
        time: scene.acquisition_time as string,
        title: 'SAR scene ingested',
        meta: scene.id,
        severity: 'low',
      })
    }

    for (const spill of spills) {
      if (parseTime(spill.detected_at) == null) continue
      collected.push({
        id: `spill:${spill.id}`,
        kind: 'spill',
        time: spill.detected_at as string,
        title: 'Oil spill detected',
        meta: `${Math.round((spill.confidence ?? 0) * 100)}% confidence · ${spill.area_m2 != null ? `${Math.round(spill.area_m2).toLocaleString()} m²` : 'area unknown'} · ${coords(spill.lat, spill.lon)}`,
        severity: confidenceSeverity(spill.confidence),
      })
    }

    for (const alert of alerts) {
      if (parseTime(alert.created_at) == null) continue
      collected.push({
        id: `alert:${alert.id}`,
        kind: 'alert',
        time: alert.created_at as string,
        title: alert.title ?? humanize(alert.type),
        meta: alert.mmsi != null ? `MMSI ${alert.mmsi}` : (alert.message ?? ''),
        severity: alert.severity,
      })
    }

    collected.sort((a, b) => {
      const ta = new Date(a.time).getTime()
      const tb = new Date(b.time).getTime()
      return tb - ta
    })

    setEvents(collected)
    setVessels(vessels)
    setAnomalies(anomalies)
    setAlerts(alerts)
    setSpills(spills)
    setScenes(scenes)
    if (!silent) {
      setError(
        vesselsRes.status === 'rejected' &&
          anomaliesRes.status === 'rejected' &&
          alertsRes.status === 'rejected' &&
          spillsRes.status === 'rejected' &&
          scenesRes.status === 'rejected',
      )
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  // Poll while playing (Task 6.7): the cadence scales with the replay speed and
  // stops entirely when paused so the map + feed freeze together.
  const loadRef = useRef(load)
  loadRef.current = load
  useEffect(() => {
    if (paused) return
    const intervalMs = Math.max(500, Math.round(POLL_BASE_MS / Math.max(speed, 0.1)))
    const id = window.setInterval(() => {
      void loadRef.current({ silent: true })
    }, intervalMs)
    return () => window.clearInterval(id)
  }, [paused, speed])

  const filtered = useMemo(
    () => (filter === 'all' ? events : events.filter((e) => e.kind === filter)),
    [events, filter],
  )

  const counts = useMemo(() => {
    const byKind: Record<EventKind, number> = {
      position: 0,
      anomaly: 0,
      sar: 0,
      spill: 0,
      alert: 0,
    }
    for (const event of events) byKind[event.kind] += 1
    return byKind
  }, [events])

  const windowStart = useMemo(() => {
    if (events.length === 0) return null
    const newest = events[0].time
    const oldest = events[events.length - 1].time
    return { oldest, newest }
  }, [events])

  // Scrub bar — chronological order (oldest first).
  const chronological = useMemo(() => [...filtered].reverse(), [filtered])
  const playhead = useMemo(() => {
    if (chronological.length === 0) return 0
    const raw = scrubIndex ?? chronological.length - 1
    return Math.max(0, Math.min(raw, chronological.length - 1))
  }, [chronological.length, scrubIndex])
  const playheadEvent = chronological.length > 0 ? chronological[playhead] : null

  // Keep a manual scrub position valid as the filtered set shrinks/grows.
  useEffect(() => {
    if (scrubIndex === null) return
    if (chronological.length === 0) {
      setScrubIndex(null)
    } else if (scrubIndex >= chronological.length) {
      setScrubIndex(chronological.length - 1)
    }
  }, [scrubIndex, chronological.length])

  const handleTogglePlay = useCallback(() => {
    // Resuming from a manual scrub returns the playhead to the live edge.
    if (paused) setScrubIndex(null)
    togglePause()
  }, [paused, togglePause])

  const refreshMs = Math.max(500, Math.round(POLL_BASE_MS / Math.max(speed, 0.1)))

  const FILTERS: { key: EventKind | 'all'; label: string }[] = [
    { key: 'all', label: 'All' },
    { key: 'position', label: `Position (${counts.position})` },
    { key: 'anomaly', label: `Anomaly (${counts.anomaly})` },
    { key: 'sar', label: `SAR (${counts.sar})` },
    { key: 'spill', label: `Spill (${counts.spill})` },
    { key: 'alert', label: `Alert (${counts.alert})` },
  ]

  const scrubMax = Math.max(0, chronological.length - 1)

  return (
    <PagePlaceholder
      sectionCode="SYS-06 / TIMELINE"
      title="Event Timeline"
      description="Chronological replay of monitoring events — position fixes, AIS anomalies, SAR ingests, spill detections, and alert escalations in a single strip. Play/Pause freezes the feed, speed buttons change the replay cadence, and the scrub bar lays the story out oldest→newest."
      owner="Task 6.7 · Demo Control"
      status="in-progress"
    >
      <ErrorToast />

      {/* Window controls */}
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div className="kpi-card">
          <p className="kpi-label">Events Loaded</p>
          <p className="kpi-value text-teal-500">{events.length.toLocaleString()}</p>
          <p className="kpi-delta text-teal-500">{filtered.length} shown</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Newest Event</p>
          <p className="kpi-value text-lg">
            {windowStart ? formatTime(windowStart.newest) : '—'}
          </p>
          <p className="kpi-delta text-slate-500">
            {windowStart ? formatDate(windowStart.newest) : 'UTC'}
          </p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Coverage</p>
          <p className="kpi-value text-lg">
            {windowStart ? formatDate(windowStart.oldest) : '—'}
          </p>
          <p className="kpi-delta text-slate-500">
            {windowStart ? `→ ${formatDate(windowStart.newest)} UTC` : 'no timestamped events'}
          </p>
        </div>
      </div>

      {/* Demo transport: play/pause + speed + scrub bar (Task 6.7) */}
      <section className="panel mb-6 p-0">
        <div className="panel-header">
          <p className="panel-title">Demo Transport</p>
          <span className={`badge ${paused ? 'severity-high' : 'severity-low'}`}>
            <span className="badge-dot" />
            {paused ? 'PAUSED' : 'PLAYING'} · {speed.toFixed(0)}x
          </span>
        </div>
        <div className="panel-body space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={handleTogglePlay}
              disabled={events.length === 0}
              className={`rounded-lg px-4 py-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                paused
                  ? 'border border-teal-400/40 bg-teal-400/10 text-teal-400 hover:bg-teal-400/20'
                  : 'border border-amber-400/40 bg-amber-400/10 text-amber-400 hover:bg-amber-400/20'
              }`}
            >
              {paused ? '▶ Play' : '❚❚ Pause'}
            </button>

            <span className="h-6 w-px bg-slate-800" />

            {REPLAY_SPEEDS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setSpeed(s)}
                className={`rounded-full border px-3 py-1 font-mono text-xs font-medium transition-colors ${
                  speed === s
                    ? 'border-cyan-400/50 bg-cyan-400/10 text-cyan-400'
                    : 'border-slate-700 bg-slate-800/60 text-slate-400 hover:text-slate-200'
                }`}
              >
                {s}x
              </button>
            ))}

            <span className="ml-auto font-mono text-xs text-slate-500">
              refresh {(refreshMs / 1000).toFixed(1)}s · {filtered.length} events
            </span>
          </div>

          {/* Chronological scrub bar */}
          <div>
            <div className="relative">
              {scrubMax > 0 && (
                <div className="pointer-events-none absolute inset-x-1 top-1/2 z-0 h-3 -translate-y-1/2">
                  {chronological.map((event, i) =>
                    event.kind === 'anomaly' || event.kind === 'sar' ? (
                      <span
                        key={event.id}
                        title={`${KIND_LABEL[event.kind]} · ${formatTime(event.time)}`}
                        className={`absolute top-1/2 h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full ${
                          event.kind === 'anomaly' ? 'bg-amber-400' : 'bg-teal-500'
                        }`}
                        style={{ left: `${(i / scrubMax) * 100}%` }}
                      />
                    ) : null,
                  )}
                </div>
              )}
              <input
                type="range"
                min={0}
                max={scrubMax}
                value={playhead}
                onChange={(e) => setScrubIndex(Number(e.target.value))}
                disabled={chronological.length === 0}
                className="relative z-10 w-full accent-cyan-400"
                aria-label="Event chronology scrubber"
              />
            </div>
            <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-slate-500">
              <span>
                {chronological.length > 0
                  ? formatTime(chronological[0].time)
                  : '—'}
              </span>
              <span className="text-cyan-400">
                {playheadEvent
                  ? `${formatTime(playheadEvent.time)} · ${KIND_LABEL[playheadEvent.kind]}`
                  : 'no timestamped events'}
              </span>
              <span>
                {chronological.length > 0
                  ? formatTime(chronological[chronological.length - 1].time)
                  : '—'}
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Filter chips */}
      <div className="mb-6 flex flex-wrap gap-2">
        {FILTERS.map((chip) => (
          <button
            key={chip.key}
            type="button"
            onClick={() => setFilter(chip.key)}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
              filter === chip.key
                ? 'border-cyan-400/50 bg-cyan-400/10 text-cyan-400'
                : 'border-slate-700 bg-slate-800/60 text-slate-400 hover:text-slate-200'
            }`}
          >
            {chip.label}
          </button>
        ))}
      </div>

      {/* Live map + alert feed — both freeze together when paused (Task 6.7) */}
      <div className="mb-6 grid gap-6 lg:grid-cols-3">
        <MapPanel
          vessels={vessels}
          anomalies={anomalies}
          alerts={alerts}
          spills={spills}
          scenes={scenes}
          selectedMmsi={selectedMmsi}
          onSelectVessel={setSelectedMmsi}
        />

        <section className="panel p-0">
          <div className="panel-header">
            <p className="panel-title">Live Alert Feed</p>
            <span className="badge severity-med">
              <span className="badge-dot" />
              {alerts.length}
            </span>
          </div>
          <div className="max-h-72 space-y-2 overflow-y-auto p-3">
            {alerts.length > 0 ? (
              alerts.slice(0, 8).map((alert) => (
                <AlertCard
                  key={alert.id}
                  alert={alert}
                  selected={alert.mmsi != null && alert.mmsi === selectedMmsi}
                  onSelect={
                    alert.mmsi != null
                      ? () => setSelectedMmsi(alert.mmsi ?? null)
                      : undefined
                  }
                />
              ))
            ) : (
              <p className="px-2 py-6 text-center text-xs text-slate-500">
                No live alerts — waiting for the feed…
              </p>
            )}
          </div>
        </section>
      </div>

      {/* Timeline strip */}
      <section className="panel p-6">
        {loading ? (
          <div className="space-y-4">
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="flex items-start gap-4">
                <div className="skeleton h-4 w-4 shrink-0 rounded-full" />
                <div className="flex-1 space-y-2">
                  <div className="skeleton h-3 w-1/3 rounded" />
                  <div className="skeleton h-3 w-1/2 rounded" />
                </div>
              </div>
            ))}
          </div>
        ) : error && events.length === 0 ? (
          <div className="py-14 text-center">
            <p className="text-sm text-red-400">
              Could not reach the monitoring APIs.
            </p>
            <p className="mt-1 text-xs text-slate-500">
              The backend may be offline — check the connection and try again.
            </p>
            <button
              type="button"
              onClick={() => void load()}
              className="mt-4 rounded-lg border border-cyan-400/40 bg-cyan-400/10 px-4 py-2 text-sm font-medium text-cyan-400 transition-colors hover:bg-cyan-400/20"
            >
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            title={
              filter === 'all'
                ? 'No timestamped events yet'
                : `No ${KIND_LABEL[filter as EventKind].toLowerCase()} events yet`
            }
            description="Events appear here the moment the live feed, detection engine, or SAR pipeline produces a timestamped record."
          />
        ) : (
          <div className="relative ml-3 border-l border-slate-800 pl-8">
            {filtered.map((event) => {
              const isPlayhead = playheadEvent != null && event.id === playheadEvent.id
              return (
                <div
                  key={event.id}
                  className={`relative pb-8 last:pb-0 ${
                    isPlayhead
                      ? 'rounded-lg border border-cyan-400/40 bg-cyan-400/5 px-3 py-2'
                      : ''
                  }`}
                >
                  <span
                    className={`absolute -left-[41px] top-1 h-2.5 w-2.5 rounded-full ring-4 ring-navy-950 ${KIND_DOT[event.kind]}`}
                  />
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="font-mono text-xs text-slate-500">
                      {formatTime(event.time)}
                    </span>
                    <span className="badge severity-low">
                      <span className="badge-dot" />
                      {KIND_LABEL[event.kind]}
                    </span>
                    {event.severity && (
                      <span className={`badge ${severityKey(event.severity)}`}>
                        <span className="badge-dot" />
                        {(event.severity || 'low').toUpperCase()}
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 text-sm font-medium text-slate-100">
                    {event.title}
                  </p>
                  <p className="mt-0.5 font-mono text-xs text-slate-500">
                    {event.meta}
                  </p>
                </div>
              )
            })}
          </div>
        )}
      </section>
    </PagePlaceholder>
  )
}

export default Timeline