import { useEffect, useMemo, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import MapPanel from '../components/MapPanel'
import ShipTable from '../components/ShipTable'
import { useConnectionStore } from '../store/connectionStore'
import { useVessels } from '../hooks/useVessels'
import { useAlerts } from '../hooks/useAlerts'
import { api } from '../api/client'
import type { AnomalyOut, SpillOut } from '../api/types'

const SEVERITY_LABEL: Record<string, string> = {
  high: 'HIGH',
  critical: 'HIGH',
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

function Dashboard() {
  const status = useConnectionStore((state) => state.status)
  const vessels = useVessels()
  const alerts = useAlerts()
  const [anomalies, setAnomalies] = useState<AnomalyOut[]>([])
  const [spills, setSpills] = useState<SpillOut[]>([])
  const [selectedMmsi, setSelectedMmsi] = useState<number | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .get<AnomalyOut[]>('/anomalies')
      .then(({ data }) => {
        if (!cancelled) setAnomalies(Array.isArray(data) ? data : [])
      })
      .catch(() => {
        /* backend not ready — store stays empty */
      })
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

  // ---- Dashboard KPIs (grounded in real backend/store data) ----
  const activeAlerts = useMemo(
    () => alerts.filter((a) => a.status === 'open').length,
    [alerts],
  )
  const vesselsTracked = vessels.length

  const anomalies24h = useMemo(() => {
    const cutoff = Date.now() - 24 * 60 * 60 * 1000
    return anomalies.filter((a) => {
      if (!a.detected_at) return true // no timestamp -> count it (safety)
      const t = new Date(a.detected_at).getTime()
      return Number.isNaN(t) ? true : t >= cutoff
    }).length
  }, [anomalies])

  const avgConfidence = useMemo(() => {
    const confidences = spills
      .map((s) => s.confidence)
      .filter((c): c is number => typeof c === 'number' && c >= 0 && c <= 1)
    if (confidences.length === 0) return null
    const avg =
      confidences.reduce((sum, c) => sum + c, 0) / confidences.length
    return Math.round(avg * 100)
  }, [spills])

  const KPIS = [
    {
      label: 'Active Alerts',
      value: String(activeAlerts),
      delta: '● open now',
      tone: activeAlerts > 0 ? 'text-red-500' : 'text-teal-500',
    },
    {
      label: 'Vessels Tracked',
      value: vesselsTracked.toLocaleString(),
      delta: 'live AIS feed',
      tone: 'text-teal-500',
    },
    {
      label: 'Anomalies / 24h',
      value: String(anomalies24h),
      delta: 'detection window',
      tone: 'text-amber-400',
    },
    {
      label: 'Avg Confidence',
      value: avgConfidence != null ? `${avgConfidence}%` : '—',
      delta: 'SAR spill detections',
      tone: 'text-teal-500',
    },
  ] as const

  const recentAnomalies = anomalies.slice(0, 6)

  return (
    <PagePlaceholder
      sectionCode="SYS-01 / DASHBOARD"
      title="Operations Dashboard"
      description="Command overview of the Gulf of Guinea monitoring surface — live vessel traffic, anomaly watch, and SAR coordination posture."
      owner="Task 6.4 · Ops View"
      status="in-progress"
    >
      {/* KPI strip — numbers match the live backend feed */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {KPIS.map((kpi) => (
          <div key={kpi.label} className="kpi-card">
            <p className="kpi-label">{kpi.label}</p>
            <p className={`kpi-value ${kpi.tone}`}>{kpi.value}</p>
            <p className={`kpi-delta ${kpi.tone}`}>{kpi.delta}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        {/* Mini map — live tactical view */}
        <section className="panel overflow-hidden p-0 lg:col-span-2">
          <div className="panel-header">
            <p className="panel-title">Operations Map</p>
            <span className="badge severity-med">
              <span className="badge-dot" />
              {status === 'live' ? 'LIVE' : 'FEED'}
            </span>
          </div>
          <MapPanel
            vessels={vessels}
            anomalies={anomalies}
            alerts={alerts}
            spills={spills}
            scenes={[]}
            selectedMmsi={selectedMmsi}
            onSelectVessel={setSelectedMmsi}
          />
        </section>

        {/* Recent anomaly feed */}
        <section className="panel p-0">
          <div className="panel-header">
            <p className="panel-title">Recent Anomalies</p>
            <span className="badge severity-med">
              <span className="badge-dot" />
              {anomalies.length}
            </span>
          </div>
          <div className="max-h-[26rem] divide-y divide-slate-800 overflow-y-auto">
            {recentAnomalies.length > 0 ? (
              recentAnomalies.map((anomaly) => {
                const severity = anomaly.severity?.toLowerCase() ?? 'low'
                const severityClass = SEVERITY_CLASS[severity] ?? 'severity-low'
                const severityLabel =
                  SEVERITY_LABEL[severity] ?? severity.toUpperCase()
                return (
                  <div
                    key={anomaly.id}
                    className="flex items-start gap-4 px-5 py-4"
                  >
                    <span className="mt-0.5 font-mono text-xs text-slate-500">
                      {formatTime(anomaly.detected_at)}
                    </span>
                    <span className={`badge ${severityClass}`}>
                      <span className="badge-dot" />
                      {severityLabel}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-slate-200">
                        {anomaly.type}
                      </p>
                      {anomaly.description ? (
                        <p className="mt-0.5 truncate text-xs text-slate-400">
                          {anomaly.description}
                        </p>
                      ) : (
                        <p className="mt-0.5 font-mono text-[11px] text-slate-500">
                          MMSI {anomaly.vessel_id ?? '—'}
                        </p>
                      )}
                    </div>
                  </div>
                )
              })
            ) : (
              <p className="px-5 py-10 text-center text-xs text-slate-500">
                No anomalies yet — waiting for the detection feed…
              </p>
            )}
          </div>
        </section>
      </div>

      {/* Tracked vessels (reusable ShipTable) */}
      <section className="panel mt-6 overflow-hidden p-0">
        <div className="panel-header">
          <p className="panel-title">Tracked Vessels</p>
          <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">
            AIS · {vessels.length} live
          </span>
        </div>
        <ShipTable vessels={vessels} limit={8} />
      </section>
    </PagePlaceholder>
  )
}

export default Dashboard
