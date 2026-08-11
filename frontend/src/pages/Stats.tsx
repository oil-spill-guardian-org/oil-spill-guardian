import PagePlaceholder from '../components/PagePlaceholder'

const STAT_BARS = [
  { label: 'Spill-like anomalies', value: '42', pct: '100', tone: 'bg-red-500' },
  { label: 'AIS gaps', value: '23', pct: '55', tone: 'bg-amber-400' },
  { label: 'Waypoint deviations', value: '17', pct: '40', tone: 'bg-cyan-400' },
  { label: 'SAR scenes ingested', value: '12', pct: '29', tone: 'bg-teal-500' },
  { label: 'Collaboration events', value: '8', pct: '19', tone: 'bg-teal-500' },
] as const

function Stats() {
  return (
    <PagePlaceholder
      sectionCode="SYS-05 / STATS"
      title="Analytics"
      description="Operational statistics and trend readouts — alert throughput, SAR coverage, and vessel-density posture over time."
      owner="Task 6.7 · Analytics"
      status="in-progress"
    >
      {/* Headline KPIs */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="kpi-card">
          <p className="kpi-label">Alerts / 24h</p>
          <p className="kpi-value">142</p>
          <p className="kpi-delta text-red-500">▲ 18.3%</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">SAR Coverage</p>
          <p className="kpi-value text-teal-500">87.2%</p>
          <p className="kpi-delta text-teal-500">▲ 3.1 pts</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Avg Response</p>
          <p className="kpi-value">4m 12s</p>
          <p className="kpi-delta text-slate-500">▼ 31s</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Data Sources</p>
          <p className="kpi-value">3</p>
          <p className="kpi-delta text-slate-500">AIS · SAR · GIS</p>
        </div>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-5">
        {/* Event mix */}
        <section className="panel lg:col-span-3">
          <div className="panel-header">
            <p className="panel-title">Event Mix · Last 7 Days</p>
          </div>
          <div className="panel-body space-y-5">
            {STAT_BARS.map((bar) => (
              <div key={bar.label}>
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="text-sm text-slate-300">{bar.label}</span>
                  <span className="font-mono text-xs text-slate-500">{bar.value}</span>
                </div>
                <div className="h-2 overflow-hidden rounded-full bg-slate-800">
                  <div
                    className={`h-full rounded-full ${bar.tone}`}
                    style={{ width: `${bar.pct}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Time window */}
        <section className="panel lg:col-span-2">
          <div className="panel-header">
            <p className="panel-title">Readout Window</p>
          </div>
          <div className="panel-body space-y-4">
            {[
              { label: 'Period', value: '2026-08-01 → 08-08' },
              { label: 'Resolution', value: '10 min' },
              { label: 'Tracked vessels', value: '1,284' },
              { label: 'Events logged', value: '991' },
              { label: 'Critical incidents', value: '2' },
            ].map((row) => (
              <div key={row.label} className="flex items-center justify-between gap-3">
                <span className="text-sm text-slate-400">{row.label}</span>
                <span className="font-mono text-xs text-slate-300">{row.value}</span>
              </div>
            ))}
            <div className="border-t border-slate-800 pt-4">
              <p className="text-xs leading-relaxed text-slate-500">
                Chart.js dashboards land here in Task 6.7 — same palette object from{' '}
                <code className="rounded bg-slate-800 px-1 font-mono text-xs text-slate-400">
                  src/styles/theme.ts
                </code>
                .
              </p>
            </div>
          </div>
        </section>
      </div>
    </PagePlaceholder>
  )
}

export default Stats
