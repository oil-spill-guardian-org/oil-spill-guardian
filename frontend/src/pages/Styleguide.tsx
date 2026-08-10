import { useMemo } from 'react'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
  type ChartOptions,
} from 'chart.js'
import { Line } from 'react-chartjs-2'
import { MapContainer, TileLayer } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import palette from '../styles/theme'
import {
  MAP_TILE_URL,
  MAP_TILE_ATTRIBUTION,
  MAP_TILE_SUBDOMAINS,
  MAP_TILE_MAX_ZOOM,
  MAP_DEFAULT_CENTER,
  MAP_DEFAULT_ZOOM,
} from '../lib/mapTiles'

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
)

const NAV_SECTIONS = [
  { id: 'colors', label: 'Color Tokens' },
  { id: 'typography', label: 'Typography & Numbers' },
  { id: 'panels', label: 'Panels' },
  { id: 'badges', label: 'Badges' },
  { id: 'kpis', label: 'KPI Cards' },
  { id: 'severity', label: 'Severity States' },
  { id: 'charts', label: 'Charts' },
  { id: 'map', label: 'Map Tiles' },
] as const

function SectionHeading({ id, title, sub }: { id: string; title: string; sub: string }) {
  return (
    <section id={id} className="scroll-mt-24">
      <div className="mb-6">
        <h2 className="text-xl font-semibold text-slate-100">{title}</h2>
        <p className="mt-1 text-sm text-slate-500">{sub}</p>
      </div>
    </section>
  )
}

function ColorSwatch({
  name,
  hex,
  className,
}: {
  name: string
  hex: string
  className: string
}) {
  return (
    <div className="panel overflow-hidden p-0">
      <div className={`h-16 w-full ${className}`} />
      <div className="px-4 py-3">
        <p className="text-sm font-medium text-slate-200">{name}</p>
        <p className="font-mono text-xs text-slate-500">{hex}</p>
      </div>
    </div>
  )
}

function Styleguide() {
  const chartData = useMemo(
    () => ({
      labels: ['00:00', '04:00', '08:00', '12:00', '16:00', '20:00', '24:00'],
      datasets: [
        {
          label: 'SAR Coverage',
          data: [12, 19, 15, 22, 28, 24, 31],
          borderColor: palette.teal[500],
          backgroundColor: `${palette.teal[500]}22`,
          tension: 0.4,
          fill: true,
        },
        {
          label: 'Alerts',
          data: [3, 5, 2, 8, 4, 9, 6],
          borderColor: palette.amber[400],
          backgroundColor: `${palette.amber[400]}22`,
          tension: 0.4,
          fill: true,
        },
        {
          label: 'Critical',
          data: [0, 1, 0, 2, 1, 3, 1],
          borderColor: palette.red[500],
          backgroundColor: `${palette.red[500]}22`,
          tension: 0.4,
          fill: true,
        },
      ],
    }),
    [],
  )

  const chartOptions = useMemo<ChartOptions<'line'>>(
    () => ({
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          labels: { color: palette.navy[300], usePointStyle: true },
        },
        tooltip: {
          backgroundColor: palette.chart.tooltipBg,
          borderColor: palette.chart.tooltipBorder,
          borderWidth: 1,
          titleColor: palette.navy[100],
          bodyColor: palette.navy[300],
        },
      },
      scales: {
        x: {
          grid: { color: palette.chart.grid },
          ticks: { color: palette.chart.tick },
        },
        y: {
          grid: { color: palette.chart.grid },
          ticks: { color: palette.chart.tick },
        },
      },
    }),
    [],
  )

  return (
    <div className="min-h-screen bg-navy-950 text-slate-300">
      {/* Top bar */}
      <header className="sticky top-0 z-40 border-b border-slate-800 bg-navy-950/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-6">
          <div className="flex items-center gap-3">
            <div className="grid h-9 w-9 place-content-center rounded-lg border border-teal-500/40 bg-teal-500/10">
              <span className="font-mono text-sm font-bold text-teal-500">OSG</span>
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-100">Oil Spill Guardian</p>
              <p className="text-xs text-slate-500">Design System · Task 6.0</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="badge severity-low">
              <span className="badge-dot" />
              Tokens Locked
            </span>
            <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">
              v0.1.0
            </span>
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-7xl gap-8 px-6 py-10">
        {/* Sidebar nav */}
        <aside className="sticky top-24 hidden h-fit w-56 shrink-0 lg:block">
          <nav className="panel p-3">
            <p className="px-3 pb-2 pt-1 text-xs font-semibold uppercase tracking-wider text-slate-500">
              Sections
            </p>
            <ul className="space-y-0.5">
              {NAV_SECTIONS.map((section) => (
                <li key={section.id}>
                  <a
                    href={`#${section.id}`}
                    className="block rounded-lg px-3 py-2 text-sm text-slate-400 transition-colors hover:bg-slate-800/60 hover:text-slate-100"
                  >
                    {section.label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        </aside>

        {/* Main content */}
        <main className="min-w-0 flex-1 space-y-14">
          {/* Hero */}
          <section>
            <div className="panel overflow-hidden">
              <div className="border-b border-slate-800 bg-gradient-to-br from-navy-900 via-navy-900 to-teal-500/10 px-8 py-10">
                <p className="font-mono text-xs uppercase tracking-widest text-teal-500">
                  Visual Identity · Command & Control
                </p>
                <h1 className="mt-3 text-3xl font-semibold text-slate-50">
                  Oil Spill Guardian — Design Language
                </h1>
                <p className="mt-3 max-w-2xl text-sm leading-relaxed text-slate-400">
                  A deep-navy monitoring surface with amber/red alert semantics and
                  teal SAR overlays. Every token below is the single source of truth
                  shared by Tailwind, Leaflet, and Chart.js.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-px bg-slate-800 sm:grid-cols-4">
                {[
                  { label: 'Base', value: '#020617', cls: 'bg-navy-950' },
                  { label: 'Surface', value: '#0f172a', cls: 'bg-navy-900' },
                  { label: 'Warning', value: '#fbbf24', cls: 'bg-amber-400' },
                  { label: 'Critical', value: '#ef4444', cls: 'bg-red-500' },
                ].map((item) => (
                  <div key={item.label} className="flex items-center gap-3 bg-navy-950 px-5 py-4">
                    <span className={`h-8 w-8 shrink-0 rounded-md border border-slate-700 ${item.cls}`} />
                    <div>
                      <p className="text-xs font-medium text-slate-300">{item.label}</p>
                      <p className="font-mono text-xs text-slate-500">{item.value}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Colors */}
          <SectionHeading
            id="colors"
            title="Color Tokens"
            sub="Locked palette — imported from src/styles/theme.ts by Tailwind, Leaflet, and Chart.js."
          />
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            <ColorSwatch name="Navy 950" hex={palette.navy[950]} className="bg-navy-950" />
            <ColorSwatch name="Navy 900" hex={palette.navy[900]} className="bg-navy-900" />
            <ColorSwatch name="Navy 800" hex={palette.navy[800]} className="bg-navy-800" />
            <ColorSwatch name="Navy 700" hex={palette.navy[700]} className="bg-navy-700" />
            <ColorSwatch name="Amber 400" hex={palette.amber[400]} className="bg-amber-400" />
            <ColorSwatch name="Red 500" hex={palette.red[500]} className="bg-red-500" />
            <ColorSwatch name="Teal 500" hex={palette.teal[500]} className="bg-teal-500" />
            <ColorSwatch name="Cyan 400" hex={palette.cyan[400]} className="bg-cyan-400" />
          </div>

          {/* Typography */}
          <SectionHeading
            id="typography"
            title="Typography & Numbers"
            sub="System UI sans for text; self-hosted JetBrains Mono for every number, KPI, and code label."
          />
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="panel p-6">
              <p className="panel-title mb-4">Sans — UI text</p>
              <div className="space-y-3">
                <p className="text-2xl font-semibold text-slate-100">Display heading</p>
                <p className="text-lg font-medium text-slate-200">Section heading</p>
                <p className="text-sm text-slate-400">
                  Body copy — system-ui, Segoe UI, Roboto. Used for labels, descriptions,
                  and operational readouts.
                </p>
                <p className="text-xs uppercase tracking-widest text-slate-500">
                  Micro label · tracking-widest
                </p>
              </div>
            </div>
            <div className="panel p-6">
              <p className="panel-title mb-4">Mono — JetBrains Mono (self-hosted)</p>
              <div className="space-y-3">
                <p className="font-mono text-2xl font-semibold text-slate-100">1,284,392</p>
                <p className="font-mono text-lg text-teal-500">+12.4% SAR coverage</p>
                <p className="font-mono text-sm text-amber-400">WARN · 3 anomalies</p>
                <p className="font-mono text-sm text-red-500">CRIT · 1 spill detected</p>
                <p className="font-mono text-xs text-slate-500">
                  lat 4.5123 · lon -1.2345 · 2026-08-08T19:42Z
                </p>
              </div>
            </div>
          </div>

          {/* Panels */}
          <SectionHeading
            id="panels"
            title="Panels"
            sub="The base surface for every card, widget, and overlay."
          />
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="panel">
              <div className="panel-header">
                <p className="panel-title">Standard Panel</p>
                <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">default</span>
              </div>
              <div className="panel-body">
                <p className="text-sm text-slate-400">
                  Rounded-xl, slate-800 border, navy-900/80 fill, subtle shadow.
                </p>
              </div>
            </div>
            <div className="panel border-teal-500/30">
              <div className="panel-header">
                <p className="panel-title">SAR Panel</p>
                <span className="badge severity-low">teal accent</span>
              </div>
              <div className="panel-body">
                <p className="text-sm text-slate-400">
                  Teal-tinted border for SAR / overlay contexts.
                </p>
              </div>
            </div>
            <div className="panel border-amber-400/30">
              <div className="panel-header">
                <p className="panel-title">Alert Panel</p>
                <span className="badge severity-med">amber accent</span>
              </div>
              <div className="panel-body">
                <p className="text-sm text-slate-400">
                  Amber-tinted border for warning contexts.
                </p>
              </div>
            </div>
          </div>

          {/* Badges */}
          <SectionHeading
            id="badges"
            title="Badges"
            sub="Status pills — neutral, low, med, high severity."
          />
          <div className="panel p-6">
            <div className="flex flex-wrap items-center gap-3">
              <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">
                <span className="badge-dot" />
                Neutral
              </span>
              <span className="badge severity-low">
                <span className="badge-dot" />
                Low · Monitored
              </span>
              <span className="badge severity-med">
                <span className="badge-dot" />
                Med · Watch
              </span>
              <span className="badge severity-high">
                <span className="badge-dot" />
                High · Critical
              </span>
              <span className="badge border-cyan-400/30 bg-cyan-400/10 text-cyan-400">
                <span className="badge-dot" />
                SAR Active
              </span>
              <span className="badge border-slate-700 bg-navy-900 text-slate-400">
                AIS · 42 vessels
              </span>
            </div>
          </div>

          {/* KPI cards */}
          <SectionHeading
            id="kpis"
            title="KPI Cards"
            sub="Number-forward metric tiles — JetBrains Mono for all values."
          />
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="kpi-card">
              <p className="kpi-label">Active Vessels</p>
              <p className="kpi-value">1,284</p>
              <p className="kpi-delta text-teal-500">▲ +12.4% vs yesterday</p>
            </div>
            <div className="kpi-card">
              <p className="kpi-label">SAR Coverage</p>
              <p className="kpi-value text-teal-500">87.2%</p>
              <p className="kpi-delta text-teal-500">▲ +3.1 pts</p>
            </div>
            <div className="kpi-card">
              <p className="kpi-label">Open Alerts</p>
              <p className="kpi-value text-amber-400">14</p>
              <p className="kpi-delta text-amber-400">● 3 new</p>
            </div>
            <div className="kpi-card">
              <p className="kpi-label">Critical Spills</p>
              <p className="kpi-value text-red-500">2</p>
              <p className="kpi-delta text-red-500">▲ +1 escalated</p>
            </div>
          </div>

          {/* Severity states */}
          <SectionHeading
            id="severity"
            title="Severity States"
            sub="severity-low / severity-med / severity-high — the semantic tokens used across badges, KPIs, and map overlays."
          />
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="panel border-teal-500/30 p-5">
              <div className="flex items-center justify-between">
                <p className="panel-title">Severity Low</p>
                <span className="badge severity-low">LOW</span>
              </div>
              <p className="mt-4 font-mono text-3xl font-semibold text-teal-500">#14b8a6</p>
              <p className="mt-2 text-sm text-slate-400">
                Monitored / normal operations. Teal-500.
              </p>
            </div>
            <div className="panel border-amber-400/30 p-5">
              <div className="flex items-center justify-between">
                <p className="panel-title">Severity Med</p>
                <span className="badge severity-med">MED</span>
              </div>
              <p className="mt-4 font-mono text-3xl font-semibold text-amber-400">#fbbf24</p>
              <p className="mt-2 text-sm text-slate-400">
                Watch / warning. Amber-400.
              </p>
            </div>
            <div className="panel border-red-500/30 p-5">
              <div className="flex items-center justify-between">
                <p className="panel-title">Severity High</p>
                <span className="badge severity-high">HIGH</span>
              </div>
              <p className="mt-4 font-mono text-3xl font-semibold text-red-500">#ef4444</p>
              <p className="mt-2 text-sm text-slate-400">
                Critical / action required. Red-500.
              </p>
            </div>
          </div>

          {/* Charts */}
          <SectionHeading
            id="charts"
            title="Charts"
            sub="Chart.js wired to the same palette object — colors can never drift."
          />
          <div className="panel p-6">
            <div className="h-72">
              <Line data={chartData} options={chartOptions} />
            </div>
          </div>

          {/* Map */}
          <SectionHeading
            id="map"
            title="Map Tiles"
            sub="CARTO dark_matter — matches the navy base and makes amber/red/teal overlays pop."
          />
          <div className="panel overflow-hidden p-0">
            <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
              <p className="panel-title">dark_all · {MAP_TILE_URL}</p>
              <span className="badge severity-low">
                <span className="badge-dot" />
                CARTO dark_matter
              </span>
            </div>
            <div className="h-[420px] w-full">
              <MapContainer
                center={MAP_DEFAULT_CENTER}
                zoom={MAP_DEFAULT_ZOOM}
                maxZoom={MAP_TILE_MAX_ZOOM}
                className="h-full w-full"
                zoomControl={false}
              >
                <TileLayer
                  url={MAP_TILE_URL}
                  attribution={MAP_TILE_ATTRIBUTION}
                  subdomains={MAP_TILE_SUBDOMAINS}
                  maxZoom={MAP_TILE_MAX_ZOOM}
                />
              </MapContainer>
            </div>
            <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 px-5 py-4">
              <span className="map-overlay-pill">
                <span className="h-2 w-2 rounded-full bg-teal-500" />
                SAR track
              </span>
              <span className="map-overlay-pill">
                <span className="h-2 w-2 rounded-full bg-amber-400" />
                Watch zone
              </span>
              <span className="map-overlay-pill">
                <span className="h-2 w-2 rounded-full bg-red-500" />
                Spill polygon
              </span>
            </div>
          </div>

          {/* Footer */}
          <footer className="border-t border-slate-800 pt-8 pb-4">
            <p className="text-xs text-slate-600">
              Oil Spill Guardian · Design System 6.0 · Tokens in{' '}
              <code className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-xs text-slate-400">
                src/styles/theme.ts
              </code>{' '}
              · Map: CARTO dark_matter · Fonts: JetBrains Mono (self-hosted)
            </p>
          </footer>
        </main>
      </div>
    </div>
  )
}

export default Styleguide