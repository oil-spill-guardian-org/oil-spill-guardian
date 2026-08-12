import { useEffect, useRef, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import { StatusIndicator } from '../components/Navbar'
import { useConnectionStore } from '../store/connectionStore'
import { playAlertSound } from '../lib/alertSound'

const KPIS = [
  { label: 'Tracked Vessels', value: '1,284', delta: '▲ 12.4%', tone: 'text-teal-500' },
  { label: 'Open Alerts', value: '14', delta: '● 3 new', tone: 'text-amber-400' },
  { label: 'Critical Spills', value: '2', delta: '▲ 1 escalated', tone: 'text-red-500' },
  { label: 'SAR Coverage', value: '87.2%', delta: '▲ 3.1 pts', tone: 'text-teal-500' },
] as const

const RECENT_EVENTS = [
  {
    time: '19:42:08Z',
    severity: 'severity-high',
    message: 'Spill-like anomaly detected — S1 VV/VH ratio — 4.5123 N 1.2345 W',
  },
  {
    time: '19:38:51Z',
    severity: 'severity-med',
    message: 'AIS gap exceeded 6 h — tanker MT Oceanus (MMSI 636019412)',
  },
  {
    time: '19:31:14Z',
    severity: 'severity-low',
    message: 'SAR scene ingested — S1A_IW_GRDH_1SDV_20260808T193112',
  },
  {
    time: '19:20:02Z',
    severity: 'severity-low',
    message: 'Waypoint deviation — fishing vessel MFV Delta Star (MMSI 667001203)',
  },
] as const

interface Toast {
  id: number
  title: string
  message: string
}

function Dashboard() {
  const status = useConnectionStore((state) => state.status)
  const [toast, setToast] = useState<Toast | null>(null)
  const dismissTimer = useRef<number | null>(null)

  // Task 9.2: show a severity toast + play the subtle 2-beep alert chime.
  // Task 6.4 will call this from the live 'alert' WebSocket event.
  const fireToast = (title: string, message: string) => {
    playAlertSound()
    const id = Date.now()
    setToast({ id, title, message })
    if (dismissTimer.current) window.clearTimeout(dismissTimer.current)
    dismissTimer.current = window.setTimeout(() => {
      setToast((current) => (current?.id === id ? null : current))
    }, 6000)
  }

  useEffect(() => {
    const t = window.setTimeout(
      () =>
        fireToast(
          'Alert #7 · HIGH',
          'Spill-like anomaly detected — S1 VV/VH ratio — 4.5123 N 1.2345 W',
        ),
      700,
    )
    return () => {
      window.clearTimeout(t)
      if (dismissTimer.current) window.clearTimeout(dismissTimer.current)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <PagePlaceholder
      sectionCode="SYS-01 / DASHBOARD"
      title="Operations Dashboard"
      description="Command overview of the Gulf of Guinea monitoring surface — live vessel traffic, anomaly watch, and SAR coordination posture."
      owner="Task 6.4 · Ops View"
      status="in-progress"
    >
      {/* KPI strip */}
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
        {/* Feed status */}
        <section className="panel">
          <div className="panel-header">
            <p className="panel-title">Data Feed</p>
          </div>
          <div className="panel-body space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-sm text-slate-400">WebSocket</span>
              <StatusIndicator status={status} format="sidebar" />
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-slate-400">AIS Stream</span>
              <span className="font-mono text-xs text-slate-500">1,284 msgs / min</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-slate-400">SAR Ingest</span>
              <span className="font-mono text-xs text-slate-500">12 scenes cached</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-slate-400">Last Update</span>
              <span className="font-mono text-xs text-slate-500">19:42:08Z</span>
            </div>
          </div>
        </section>

        {/* Alert queue */}
        <section className="panel lg:col-span-2">
          <div className="panel-header">
            <p className="panel-title">Live Event Queue</p>
            <div className="flex items-center gap-2">
              <span className="badge severity-med">
                <span className="badge-dot" />
                4 recent
              </span>
              <button
                type="button"
                onClick={() =>
                  fireToast(
                    'Alert #7 · HIGH',
                    'Simulated spill-like anomaly — S1 VV/VH ratio — 4.5123 N 1.2345 W',
                  )
                }
                className="rounded-lg border border-red-500/40 bg-red-500/10 px-2.5 py-1 text-xs font-medium text-red-400 transition-colors hover:bg-red-500/20"
              >
                Simulate alert
              </button>
            </div>
          </div>
          <div className="divide-y divide-slate-800">
            {RECENT_EVENTS.map((event) => (
              <div key={event.time} className="flex items-start gap-4 px-5 py-4">
                <span className="font-mono text-xs text-slate-500">{event.time}</span>
                <span className={`badge ${event.severity}`}>
                  <span className="badge-dot" />
                  {event.severity === 'severity-low'
                    ? 'LOW'
                    : event.severity === 'severity-med'
                      ? 'MED'
                      : 'HIGH'}
                </span>
                <p className="flex-1 text-sm text-slate-300">{event.message}</p>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* Task 9.2: severity toast shown with the alert chime */}
      {toast && (
        <div
          role="status"
          className="fixed bottom-5 right-5 z-50 w-80 max-w-[calc(100vw-2rem)]"
        >
          <div className="panel border-red-500/40 p-4 shadow-panel-hover">
            <div className="flex items-start gap-3">
              <svg
                className="mt-0.5 h-5 w-5 shrink-0 text-red-500"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M12 4.5 L21 19.5 L3 19.5 Z" />
                <path d="M12 9.5 L12 14" />
                <circle cx="12" cy="16.4" r="0.9" fill="currentColor" stroke="none" />
              </svg>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold text-slate-100">{toast.title}</p>
                <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
                  {toast.message}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setToast(null)}
                className="shrink-0 text-slate-500 transition-colors hover:text-slate-200"
                aria-label="Dismiss alert"
              >
                <svg
                  className="h-4 w-4"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                >
                  <path d="M6 6 L18 18 M18 6 L6 18" />
                </svg>
              </button>
            </div>
          </div>
        </div>
      )}
    </PagePlaceholder>
  )
}

export default Dashboard
