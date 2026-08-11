import PagePlaceholder from '../components/PagePlaceholder'

const SETTINGS_ROWS = [
  {
    label: 'API Base URL',
    value: 'http://localhost:8000',
    detail: 'Backend REST + WebSocket endpoint',
  },
  {
    label: 'WebSocket Feed',
    value: 'ws://localhost:8000/ws/live',
    detail: 'Task 6.2 owns the live connection',
  },
  {
    label: 'Map Tiles',
    value: 'CARTO dark_matter (dark_all)',
    detail: 'Self-hostable · no API key required',
  },
  {
    label: 'Font',
    value: 'JetBrains Mono (self-hosted)',
    detail: 'Weights 400 / 500 / 600 · offline',
  },
  {
    label: 'Severity Semantics',
    value: 'teal / amber / red',
    detail: 'low / med / high · locked in theme.ts',
  },
] as const

function Settings() {
  return (
    <PagePlaceholder
      sectionCode="SYS-07 / SETTINGS"
      title="System Settings"
      description="Operational configuration for the monitoring surface — endpoints, tile sources, and display tokens."
      owner="Task 6.9 · Configuration"
      status="in-progress"
    >
      {/* Runtime identity */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="kpi-card">
          <p className="kpi-label">Version</p>
          <p className="kpi-value text-teal-500">0.1.0</p>
          <p className="kpi-delta text-slate-500">design system 6.0</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Environment</p>
          <p className="kpi-value text-lg">DEVELOPMENT</p>
          <p className="kpi-delta text-slate-500">localhost</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Data Sources</p>
          <p className="kpi-value">3</p>
          <p className="kpi-delta text-slate-500">AIS · SAR · GIS</p>
        </div>
      </div>

      {/* Configuration table */}
      <section className="panel mt-6 overflow-hidden p-0">
        <div className="panel-header">
          <p className="panel-title">Configuration Registry</p>
          <span className="badge severity-low">
            <span className="badge-dot" />
            read-only
          </span>
        </div>
        <div className="divide-y divide-slate-800">
          {SETTINGS_ROWS.map((row) => (
            <div
              key={row.label}
              className="flex flex-wrap items-center justify-between gap-3 px-5 py-4"
            >
              <div>
                <p className="text-sm font-medium text-slate-200">{row.label}</p>
                <p className="mt-0.5 text-xs text-slate-500">{row.detail}</p>
              </div>
              <code className="rounded-lg border border-slate-800 bg-navy-950 px-3 py-1.5 font-mono text-xs text-cyan-400">
                {row.value}
              </code>
            </div>
          ))}
        </div>
      </section>

      {/* Notice */}
      <div className="mt-6 flex items-start gap-3 rounded-xl border border-amber-400/30 bg-amber-400/5 px-5 py-4">
        <span className="badge severity-med">
          <span className="badge-dot" />
          NOTE
        </span>
        <p className="text-sm leading-relaxed text-slate-400">
          Editable configuration UI — API keys, watch zones, and ingestion
          toggles — is owned by Task 6.9. This registry documents the current
          operational contract so the app shell ships with a coherent settings
          surface.
        </p>
      </div>
    </PagePlaceholder>
  )
}

export default Settings
