/**
 * Event Timeline (Task 6.8) — chronological replay of real monitoring events.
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
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import EmptyState from '../components/EmptyState'
import ErrorToast from '../components/ErrorToast'
import { api } from '../api/client'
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

interface SceneEntry {
  id: string
  title?: string | null
  acquisition_time?: string | null
}

interface ScenesResponse {
  count?: number
  scenes?: SceneEntry[]
}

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
  const [events, setEvents] = useState<TimelineEvent[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [filter, setFilter] = useState<EventKind | 'all'>('all')

  const load = useCallback(async () => {
    setLoading(true)
    setError(false)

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
    setError(
      vesselsRes.status === 'rejected' &&
        anomaliesRes.status === 'rejected' &&
        alertsRes.status === 'rejected' &&
        spillsRes.status === 'rejected' &&
        scenesRes.status === 'rejected',
    )
    setLoading(false)
  }, [])

  useEffect(() => {
    void load()
  }, [load])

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

  const FILTERS: { key: EventKind | 'all'; label: string }[] = [
    { key: 'all', label: 'All' },
    { key: 'position', label: `Position (${counts.position})` },
    { key: 'anomaly', label: `Anomaly (${counts.anomaly})` },
    { key: 'sar', label: `SAR (${counts.sar})` },
    { key: 'spill', label: `Spill (${counts.spill})` },
    { key: 'alert', label: `Alert (${counts.alert})` },
  ]

  return (
    <PagePlaceholder
      sectionCode="SYS-06 / TIMELINE"
      title="Event Timeline"
      description="Chronological replay of monitoring events — position fixes, AIS anomalies, SAR ingests, spill detections, and alert escalations in a single strip."
      owner="Task 6.8 · Timeline"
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
            {filtered.map((event) => (
              <div key={event.id} className="relative pb-8 last:pb-0">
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
            ))}
          </div>
        )}
      </section>
    </PagePlaceholder>
  )
}

export default Timeline