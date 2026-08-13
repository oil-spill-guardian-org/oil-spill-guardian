import type { AlertListItem } from '../api/types'

const SEVERITY_CLASS: Record<string, string> = {
  high: 'severity-high',
  med: 'severity-med',
  medium: 'severity-med',
  low: 'severity-low',
}

const SEVERITY_LABEL: Record<string, string> = {
  high: 'HIGH',
  med: 'MED',
  medium: 'MED',
  low: 'LOW',
}

interface AlertCardProps {
  alert: AlertListItem
  /** Optionally show an explicit confidence (0..1) readout, e.g. from a spill. */
  confidence?: number | null
  onSelect?: () => void
  selected?: boolean
}

/**
 * Task 9.3 — a live alert card for the operations screen. Shows severity,
 * type, title/message and timestamp, plus a confidence readout when present.
 * Clicking an alert (e.g. a vessel-backed anomaly) can drive a map selection.
 */
function AlertCard({ alert, confidence, onSelect, selected }: AlertCardProps) {
  const severity = alert.severity ?? 'med'
  const severityClass = SEVERITY_CLASS[severity] ?? 'severity-med'
  const severityLabel = SEVERITY_LABEL[severity] ?? severity.toUpperCase()
  const confidencePct =
    confidence != null ? Math.round(confidence * 100) : null

  return (
    <button
      type="button"
      onClick={onSelect}
      className={`w-full rounded-lg border px-4 py-3 text-left transition-colors ${
        selected
          ? 'border-cyan-400/50 bg-cyan-400/10'
          : 'border-slate-800 bg-navy-900/60 hover:border-slate-700 hover:bg-navy-900'
      }`}
    >
      <div className="flex items-center justify-between gap-3">
        <span className={`badge ${severityClass}`}>
          <span className="badge-dot" />
          {severityLabel}
        </span>
        <span className="font-mono text-[10px] text-slate-500">
          {alert.created_at
            ? new Date(alert.created_at).toLocaleTimeString()
            : '—'}
        </span>
      </div>

      <p className="mt-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
        {alert.type}
      </p>
      <p className="mt-1 text-sm font-medium text-slate-100">{alert.title}</p>
      {alert.message ? (
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          {alert.message}
        </p>
      ) : null}

      {(confidencePct != null || alert.mmsi != null) && (
        <div className="mt-2 flex items-center justify-between border-t border-slate-800 pt-2">
          {confidencePct != null && (
            <span className="font-mono text-[10px] text-red-400/80">
              conf {confidencePct}%
            </span>
          )}
          {alert.mmsi != null && (
            <span className="font-mono text-[10px] text-slate-500">
              MMSI {alert.mmsi}
            </span>
          )}
        </div>
      )}
    </button>
  )
}

export default AlertCard
