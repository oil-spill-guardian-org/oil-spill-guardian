import PagePlaceholder from '../components/PagePlaceholder'

const ALERT_ROWS = [
  {
    id: 'ALT-2041',
    time: '19:42:08Z',
    severity: 'severity-high',
    type: 'Spill-like anomaly',
    source: 'SAR · S1 VV/VH',
    detail: '4.5123 N 1.2345 W · conf 0.87',
  },
  {
    id: 'ALT-2040',
    time: '19:38:51Z',
    severity: 'severity-med',
    type: 'AIS gap > 6h',
    source: 'AIS · MMSI 636019412',
    detail: 'MT Oceanus · tanker',
  },
  {
    id: 'ALT-2039',
    time: '19:20:02Z',
    severity: 'severity-med',
    type: 'Waypoint deviation',
    source: 'AIS · MMSI 667001203',
    detail: 'MFV Delta Star · 3.1 nm',
  },
  {
    id: 'ALT-2038',
    time: '18:55:33Z',
    severity: 'severity-low',
    type: 'Vessel entering watch zone',
    source: 'AIS · MMSI 224912340',
    detail: 'Zone WZ-07 · Gulf of Guinea',
  },
  {
    id: 'ALT-2037',
    time: '18:41:09Z',
    severity: 'severity-low',
    type: 'SAR scene ingested',
    source: 'Sentinel-1',
    detail: 'S1A_IW_GRDH_1SDV_20260808T184109',
  },
] as const

const SEVERITY_LABEL = {
  'severity-high': 'HIGH',
  'severity-med': 'MED',
  'severity-low': 'LOW',
} as const

function Alerts() {
  return (
    <PagePlaceholder
      sectionCode="SYS-03 / ALERTS"
      title="Alert Center"
      description="Priority-sorted anomaly and incident queue — every alert carries severity, source, and confidence for triage."
      owner="Task 6.5 · Alerting"
      status="in-progress"
    >
      {/* Queue summary */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="kpi-card">
          <p className="kpi-label">Critical</p>
          <p className="kpi-value text-red-500">2</p>
          <p className="kpi-delta text-red-500">requires action</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Watch</p>
          <p className="kpi-value text-amber-400">5</p>
          <p className="kpi-delta text-amber-400">monitoring</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Resolved · 24h</p>
          <p className="kpi-value text-teal-500">11</p>
          <p className="kpi-delta text-teal-500">auto-closed</p>
        </div>
      </div>

      {/* Alert table */}
      <section className="panel mt-6 overflow-hidden p-0">
        <div className="panel-header">
          <p className="panel-title">Active Queue</p>
          <span className="badge severity-med">
            <span className="badge-dot" />
            7 open
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-500">
                <th className="px-5 py-3 font-medium">ID</th>
                <th className="px-5 py-3 font-medium">Time</th>
                <th className="px-5 py-3 font-medium">Severity</th>
                <th className="px-5 py-3 font-medium">Type</th>
                <th className="px-5 py-3 font-medium">Source</th>
                <th className="px-5 py-3 font-medium">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {ALERT_ROWS.map((alert) => (
                <tr key={alert.id} className="text-slate-300 hover:bg-slate-800/30">
                  <td className="px-5 py-3 font-mono text-xs text-slate-400">{alert.id}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-500">{alert.time}</td>
                  <td className="px-5 py-3">
                    <span className={`badge ${alert.severity}`}>
                      <span className="badge-dot" />
                      {SEVERITY_LABEL[alert.severity]}
                    </span>
                  </td>
                  <td className="px-5 py-3 text-slate-200">{alert.type}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-400">{alert.source}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-500">{alert.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </PagePlaceholder>
  )
}

export default Alerts
