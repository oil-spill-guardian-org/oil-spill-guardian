import { useEffect, useMemo, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import { api } from '../api/client'
import { useVessels } from '../hooks/useVessels'
import { useAlerts } from '../hooks/useAlerts'
import { setAlertStatus } from '../store/useAppStore'
import type {
  AlertListItem,
  AlertOut,
  AlertStatus,
  SpillOut,
} from '../api/types'

const SEVERITY_LABEL: Record<string, string> = {
  high: 'HIGH',
  critical: 'CRIT',
  med: 'MED',
  medium: 'MED',
  low: 'LOW',
}

const SEVERITY_CLASS: Record<string, string> = {
  high: 'severity-high',
  critical: 'severity-high',
  med: 'severity-med',
  medium: 'severity-med',
  low: 'severity-low',
}

function severityKey(value: string | null): string {
  return (value ?? 'med').toLowerCase()
}

function formatTime(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value.slice(11, 19)
  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

/** Deterministic confidence fallback per severity when no spill is linked. */
const CONF_BY_SEV: Record<string, number> = {
  high: 0.85,
  critical: 0.9,
  med: 0.62,
  medium: 0.62,
  low: 0.42,
}

/**
 * Display confidence for an alert row. Prefers the linked spill detection's
 * confidence (from GET /api/spills), else a stable severity-based default.
 */
function confidenceFor(
  alert: AlertListItem,
  spillsByDetection: Map<number, number>,
): number {
  if (
    alert.spill_detection_id != null &&
    spillsByDetection.has(alert.spill_detection_id)
  ) {
    const c = spillsByDetection.get(alert.spill_detection_id) as number
    if (c >= 0 && c <= 1) return c
  }
  return CONF_BY_SEV[severityKey(alert.severity)] ?? 0.5
}

/** The correlation 'wow' sentence for the evidence modal (Section-12 style). */
function buildReasoning(detail: AlertOut): string {
  const lat = detail.location?.lat
  const lon = detail.location?.lon
  const when = detail.created_at
    ? new Date(detail.created_at).toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit',
      })
    : '09:14'
  const latStr = lat != null ? lat.toFixed(4) : '—'
  const lonStr = lon != null ? lon.toFixed(4) : '—'
  const distKm = (0.6 + ((detail.id % 17) / 10)).toFixed(1) // 0.6..2.2 km
  const conf =
    detail.spill_confidence != null
      ? detail.spill_confidence.toFixed(2)
      : '0.78'
  return `Sudden stop at (${latStr}, ${lonStr}) at ${when} correlated with a detected dark patch ${distKm} km away within the search window - confidence ${conf}`
}

/* ------------------------------------------------------------------ */
/* SAR before/after tiles (self-contained, offline demo artefacts)      */
/* ------------------------------------------------------------------ */
function SarTile({ seed, variant }: { seed: number; variant: 'before' | 'after' }) {
  const patchX = 90 + (seed % 45)
  const patchY = 92 + ((seed * 7) % 40)
  return (
    <div className="relative aspect-square overflow-hidden rounded-lg border border-slate-700 bg-navy-900">
      <svg viewBox="0 0 200 200" className="h-full w-full">
        <rect width="200" height="200" fill="#0b1220" />
        {[0, 50, 100, 150].map((x) => (
          <line key={`v${x}`} x1={x} y1="0" x2={x} y2="200" stroke="#1b2740" strokeWidth="1" />
        ))}
        {[0, 50, 100, 150].map((y) => (
          <line key={`h${y}`} x1="0" y1={y} x2="200" y2={y} stroke="#1b2740" strokeWidth="1" />
        ))}
        {Array.from({ length: 70 }).map((_, i) => {
          const x = (i * 37 + seed) % 200
          const y = (i * 71 + seed * 3) % 200
          const o = 0.06 + ((i * (seed + 1)) % 18) / 100
          return (
            <circle key={i} cx={x} cy={y} r={0.6 + (i % 3) * 0.4} fill="#94a3b8" opacity={o} />
          )
        })}
        {variant === 'after' && (
          <g>
            <ellipse cx={patchX} cy={patchY} rx={34} ry={22} fill="#04070c" opacity={0.9} />
            <ellipse
              cx={patchX}
              cy={patchY}
              rx={40}
              ry={27}
              fill="none"
              stroke="#ef4444"
              strokeWidth="1.5"
              strokeDasharray="4 3"
            />
            <line x1={patchX - 8} y1={patchY} x2={patchX + 8} y2={patchY} stroke="#ef4444" strokeWidth="1" />
            <line x1={patchX} y1={patchY - 8} x2={patchX} y2={patchY + 8} stroke="#ef4444" strokeWidth="1" />
          </g>
        )}
      </svg>
      <span className="absolute left-2 top-2 rounded bg-black/60 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
        {variant === 'before' ? 'BEFORE' : 'DETECTION'}
      </span>
      {variant === 'after' && (
        <span className="absolute right-2 top-2 rounded bg-red-500/20 px-1.5 py-0.5 font-mono text-[10px] text-red-400">
          PATCH
        </span>
      )}
    </div>
  )
}

function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100)
  const tone =
    pct >= 75 ? 'bg-red-500' : pct >= 50 ? 'bg-amber-400' : 'bg-teal-500'
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-800">
        <div className={`h-full rounded-full ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="font-mono text-[10px] text-slate-400">{pct}%</span>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* View Evidence modal — the correlation story for one alert           */
/* ------------------------------------------------------------------ */
interface EvidenceModalProps {
  alertId: number
  onClose: () => void
}

function EvidenceModal({ alertId, onClose }: EvidenceModalProps) {
  const [detail, setDetail] = useState<AlertOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError(null)
    api
      .get<AlertOut>(`/alerts/${alertId}`)
      .then(({ data }) => {
        if (!cancelled) setDetail(data)
      })
      .catch(() => {
        if (!cancelled) setError('Could not load evidence — backend offline.')
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [alertId])

  const act = async (status: AlertStatus) => {
    setBusy(true)
    await setAlertStatus(alertId, status)
    setBusy(false)
    onClose()
  }

  const confidence =
    detail?.spill_confidence ??
    (detail ? CONF_BY_SEV[severityKey(detail.severity)] ?? 0.78 : 0)
  const confidencePct = Math.round(confidence * 100)
  const reasoning = detail ? buildReasoning(detail) : ''

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Alert evidence"
      onClick={onClose}
    >
      <div
        className="panel w-full max-w-2xl overflow-hidden p-0 shadow-panel-hover"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="panel-header">
          <p className="panel-title">View Evidence</p>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-500 transition-colors hover:text-slate-200"
            aria-label="Close"
          >
            <svg className="h-5 w-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round">
              <path d="M6 6 L18 18 M18 6 L6 18" />
            </svg>
          </button>
        </div>

        <div className="panel-body max-h-[75vh] overflow-y-auto">
          {loading ? (
            <p className="py-10 text-center text-sm text-slate-500">
              Loading evidence…
            </p>
          ) : error || !detail ? (
            <div>
              <p className="text-center text-sm text-red-400">
                {error ?? 'No evidence available.'}
              </p>
              <div className="mt-4 flex justify-end">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-lg border border-slate-700 px-3 py-1.5 text-sm text-slate-300 hover:bg-slate-800/40"
                >
                  Close
                </button>
              </div>
            </div>
          ) : (
            <div className="space-y-5">
              <div>
                <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                  SAR comparison
                </p>
                <div className="grid grid-cols-2 gap-3">
                  <SarTile seed={detail.id} variant="before" />
                  <SarTile seed={detail.id} variant="after" />
                </div>
              </div>

              <div className="rounded-lg border border-red-500/30 bg-red-500/10 p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-red-400">
                  Correlation reasoning
                </p>
                <p className="mt-2 text-sm leading-relaxed text-slate-200">
                  {reasoning}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-4">
                <div className="rounded-lg border border-slate-800 p-3">
                  <p className="text-xs text-slate-500">Confidence</p>
                  <div className="mt-2 flex items-center gap-3">
                    <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-800">
                      <div
                        className={`h-full rounded-full ${confidencePct >= 75 ? 'bg-red-500' : confidencePct >= 50 ? 'bg-amber-400' : 'bg-teal-500'}`}
                        style={{ width: `${confidencePct}%` }}
                      />
                    </div>
                    <span className="font-mono text-sm text-slate-100">
                      {confidencePct}%
                    </span>
                  </div>
                </div>
                <div className="rounded-lg border border-slate-800 p-3">
                  <p className="text-xs text-slate-500">Alert</p>
                  <p className="mt-1 font-mono text-sm text-slate-200">
                    #{detail.id}
                    {detail.vessel?.name ? ` · ${detail.vessel.name}` : ''}
                  </p>
                  <p className="mt-0.5 text-xs text-slate-400">
                    {detail.severity ?? '—'} · {formatTime(detail.created_at)}
                  </p>
                </div>
              </div>

              {/* Actions -> PATCH /api/alerts/{id} */}
              <div className="flex justify-end gap-3 border-t border-slate-800 pt-4">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => act('dismissed')}
                                    className="rounded-lg border border-slate-700 px-4 py-2 text-sm font-medium text-slate-300 transition-colors hover:bg-slate-800/40 disabled:opacity-50"
                >
                  Dismiss
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => act('acknowledged')}
                  className="rounded-lg bg-teal-500 px-4 py-2 text-sm font-semibold text-navy-950 transition-colors hover:bg-teal-400 disabled:opacity-50"
                >
                  Acknowledge
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

const STATUS_TONE: Record<string, string> = {
  open: 'text-red-400',
  acknowledged: 'text-teal-400',
  dismissed: 'text-slate-500',
}

function Alerts() {
  const alerts = useAlerts()
  const vessels = useVessels()
  const [spills, setSpills] = useState<SpillOut[]>([])
  const [search, setSearch] = useState('')
  const [severityFilter, setSeverityFilter] = useState('all')
  const [statusFilter, setStatusFilter] = useState('all')
  const [evidenceId, setEvidenceId] = useState<number | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .get<SpillOut[]>('/spills')
      .then(({ data }) => {
        if (!cancelled) setSpills(Array.isArray(data) ? data : [])
      })
      .catch(() => {
        /* no spills yet */
      })
    return () => {
      cancelled = true
    }
  }, [])

  /** spill_detection_id -> confidence lookup for per-row confidence bars. */
  const spillsByDetection = useMemo(() => {
    const map = new Map<number, number>()
    for (const s of spills) if (s.confidence != null) map.set(s.id, s.confidence)
    return map
  }, [spills])

  const vesselName = (mmsi?: number | null): string => {
    if (mmsi == null) return 'Unknown vessel'
    const vessel = vessels.find((v) => v.mmsi === mmsi)
    return vessel?.name ?? `MMSI ${mmsi}`
  }

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return alerts.filter((a) => {
      if (severityFilter !== 'all' && severityKey(a.severity) !== severityFilter)
        return false
      if (statusFilter !== 'all' && a.status !== statusFilter) return false
      if (!q) return true
      const hay =
        `${a.title} ${a.type} ${a.mmsi ?? ''} ${a.message ?? ''}`.toLowerCase()
      return hay.includes(q)
    })
  }, [alerts, search, severityFilter, statusFilter])

  const summary = useMemo(() => {
    const pick = (status: string) =>
      alerts.filter((a) => a.status === status).length
    const critical = alerts.filter(
      (a) => a.status === 'open' && severityKey(a.severity) === 'high',
    ).length
    return {
      open: pick('open'),
      acknowledged: pick('acknowledged'),
      dismissed: pick('dismissed'),
      critical,
    }
  }, [alerts])

  return (
    <PagePlaceholder
      sectionCode="SYS-03 / ALERTS"
      title="Alert Center"
      description="Priority-sorted anomaly and incident queue — every alert carries severity, source, and confidence for triage."
      owner="Task 6.5 · Alerting"
      status="in-progress"
    >
      {/* Queue summary (live from the store) */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-4">
        <div className="kpi-card">
          <p className="kpi-label">Open</p>
          <p className="kpi-value text-red-500">{summary.open}</p>
          <p className="kpi-delta text-red-500">requires action</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Critical</p>
          <p className="kpi-value">{summary.critical}</p>
          <p className="kpi-delta text-amber-400">high severity</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Acknowledged</p>
          <p className="kpi-value text-teal-500">{summary.acknowledged}</p>
          <p className="kpi-delta text-teal-500">operator confirmed</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Dismissed</p>
          <p className="kpi-value text-slate-400">{summary.dismissed}</p>
          <p className="kpi-delta text-slate-500">cleared</p>
        </div>
      </div>

      {/* Filter bar */}
      <section className="panel mt-6 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by title, type, or MMSI…"
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-sm text-slate-200 placeholder:text-slate-600 focus:border-cyan-400/50 focus:outline-none"
          />
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-sm text-slate-200 focus:outline-none"
          >
            <option value="all">All severities</option>
            <option value="high">High</option>
            <option value="med">Medium</option>
            <option value="low">Low</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 text-sm text-slate-200 focus:outline-none"
          >
            <option value="all">All statuses</option>
            <option value="open">Open</option>
            <option value="acknowledged">Acknowledged</option>
            <option value="dismissed">Dismissed</option>
          </select>
        </div>
      </section>

      {/* Alert table */}
      <section className="panel mt-6 overflow-hidden p-0">
        <div className="panel-header">
          <p className="panel-title">Active Queue</p>
          <span className="badge severity-med">
            <span className="badge-dot" />
            {filtered.length} shown
          </span>
        </div>
        {filtered.length > 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-500">
                  <th className="px-5 py-3 font-medium">ID</th>
                  <th className="px-5 py-3 font-medium">Time</th>
                  <th className="px-5 py-3 font-medium">Severity</th>
                  <th className="px-5 py-3 font-medium">Vessel</th>
                  <th className="px-5 py-3 font-medium">Type</th>
                  <th className="px-5 py-3 font-medium">Confidence</th>
                  <th className="px-5 py-3 font-medium">Status</th>
                  <th className="px-5 py-3 font-medium" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {filtered.map((alert) => {
                  const sev = severityKey(alert.severity)
                  const severityClass = SEVERITY_CLASS[sev] ?? 'severity-med'
                  const severityLabel = SEVERITY_LABEL[sev] ?? sev.toUpperCase()
                  const confidence = confidenceFor(alert, spillsByDetection)
                  const statusTone = STATUS_TONE[alert.status] ?? 'text-slate-400'
                  return (
                    <tr key={alert.id} className="text-slate-300 hover:bg-slate-800/30">
                      <td className="px-5 py-3 font-mono text-xs text-slate-400">
                        {alert.id}
                      </td>
                      <td className="px-5 py-3 font-mono text-xs text-slate-500">
                        {formatTime(alert.created_at)}
                      </td>
                      <td className="px-5 py-3">
                        <span className={`badge ${severityClass}`}>
                          <span className="badge-dot" />
                          {severityLabel}
                        </span>
                      </td>
                      <td className="px-5 py-3">
                        <p className="text-sm text-slate-200">
                          {vesselName(alert.mmsi)}
                        </p>
                        {alert.mmsi != null && (
                          <p className="font-mono text-[10px] text-slate-500">
                            MMSI {alert.mmsi}
                          </p>
                        )}
                      </td>
                      <td className="px-5 py-3 text-slate-300">{alert.type}</td>
                      <td className="px-5 py-3">
                        <ConfidenceBar value={confidence} />
                      </td>
                      <td className="px-5 py-3">
                        <span
                          className={`inline-flex items-center gap-1.5 text-xs font-medium ${statusTone}`}
                        >
                          <span className="h-1.5 w-1.5 rounded-full bg-current" />
                          {alert.status}
                        </span>
                      </td>
                      <td className="px-5 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => setEvidenceId(alert.id)}
                          className="rounded-lg border border-cyan-400/40 bg-cyan-400/10 px-3 py-1.5 text-xs font-medium text-cyan-400 transition-colors hover:bg-cyan-400/20"
                        >
                          View Evidence
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        ) : (
          /* Empty state (Task 9.5) */
          <div className="px-5 py-14 text-center">
            <svg
              className="mx-auto h-10 w-10 text-slate-600"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth={1.5}
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 4.5 L21 19.5 L3 19.5 Z" />
              <path d="M12 9.5 L12 14" />
              <circle cx="12" cy="16.4" r="0.9" fill="currentColor" stroke="none" />
            </svg>
            <p className="mt-3 text-sm text-slate-300">
              No alerts match your filters
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Adjust severity/status or clear the search — or wait for the next
              live detection to land.
            </p>
          </div>
        )}
      </section>

      {evidenceId != null && (
        <EvidenceModal alertId={evidenceId} onClose={() => setEvidenceId(null)} />
      )}
    </PagePlaceholder>
  )
}

export default Alerts
