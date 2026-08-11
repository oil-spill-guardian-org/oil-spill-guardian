import PagePlaceholder from '../components/PagePlaceholder'

const TIMELINE_EVENTS = [
  {
    time: '19:42',
    severity: 'severity-high',
    title: 'Spill-like anomaly detected',
    meta: 'SAR · 4.5123 N 1.2345 W · conf 0.87',
  },
  {
    time: '19:38',
    severity: 'severity-med',
    title: 'AIS gap exceeded 6h',
    meta: 'MMSI 636019412 · MT Oceanus',
  },
  {
    time: '19:31',
    severity: 'severity-low',
    title: 'SAR scene ingested',
    meta: 'S1A_IW_GRDH_1SDV_20260808T193112',
  },
  {
    time: '19:20',
    severity: 'severity-med',
    title: 'Waypoint deviation',
    meta: 'MMSI 667001203 · MFV Delta Star',
  },
  {
    time: '18:55',
    severity: 'severity-low',
    title: 'Vessel entered watch zone WZ-07',
    meta: 'MMSI 224912340',
  },
  {
    time: '18:41',
    severity: 'severity-low',
    title: 'SAR scene ingested',
    meta: 'S1A_IW_GRDH_1SDV_20260808T184109',
  },
] as const

const SEVERITY_LABEL = {
  'severity-high': 'HIGH',
  'severity-med': 'MED',
  'severity-low': 'LOW',
} as const

function Timeline() {
  return (
    <PagePlaceholder
      sectionCode="SYS-06 / TIMELINE"
      title="Event Timeline"
      description="Chronological replay of monitoring events — SAR ingests, AIS anomalies, and alert escalations in a single strip."
      owner="Task 6.8 · Timeline"
      status="in-progress"
    >
      {/* Window controls */}
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        <div className="kpi-card">
          <p className="kpi-label">Events / 24h</p>
          <p className="kpi-value">991</p>
          <p className="kpi-delta text-teal-500">▲ 5.2% vs prev</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Window Start</p>
          <p className="kpi-value text-lg">2026-08-08 00:00Z</p>
          <p className="kpi-delta text-slate-500">UTC</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Playback</p>
          <p className="kpi-value text-lg text-amber-400">PAUSED</p>
          <p className="kpi-delta text-slate-500">(replay harness lands in Task 6.2)</p>
        </div>
      </div>

      {/* Timeline strip */}
      <section className="panel p-6">
        <div className="relative ml-3 border-l border-slate-800 pl-8">
          {TIMELINE_EVENTS.map((event) => (
            <div key={`${event.time}-${event.title}`} className="relative pb-8 last:pb-0">
              <span
                className={`absolute -left-[41px] top-1 h-2.5 w-2.5 rounded-full ring-4 ring-navy-950 ${
                  event.severity === 'severity-high'
                    ? 'bg-red-500'
                    : event.severity === 'severity-med'
                      ? 'bg-amber-400'
                      : 'bg-teal-500'
                }`}
              />
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-mono text-xs text-slate-500">{event.time}</span>
                <span className={`badge ${event.severity}`}>
                  <span className="badge-dot" />
                  {SEVERITY_LABEL[event.severity]}
                </span>
              </div>
              <p className="mt-1.5 text-sm font-medium text-slate-100">{event.title}</p>
              <p className="mt-0.5 font-mono text-xs text-slate-500">{event.meta}</p>
            </div>
          ))}
        </div>
      </section>
    </PagePlaceholder>
  )
}

export default Timeline
