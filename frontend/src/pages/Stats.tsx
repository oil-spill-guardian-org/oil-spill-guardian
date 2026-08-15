/**
 * Statistics (Task 6.7) — GET /api/stats rendered 1:1 with Chart.js v4.
 *
 * Every number on this page comes straight from the aggregate endpoint, so the
 * charts always match the database exactly:
 *
 *   anomalies_per_day   -> bar (last 14 days)
 *   spills_by_region    -> bar (demo-box grid cells R0_C0..R3_C3)
 *   confidence_histogram-> bar (10 bins of 0..1)
 *   alerts_by_severity  -> doughnut (teal/amber/red severity palette)
 *
 * No client-side fabrication — if the endpoint returns nothing, the page shows
 * an explicit empty state instead of inventing bars.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  BarElement,
  ArcElement,
  Tooltip,
  Legend,
  type ChartOptions,
  type ChartData,
} from 'chart.js'
import { Bar, Doughnut } from 'react-chartjs-2'
import PagePlaceholder from '../components/PagePlaceholder'
import EmptyState from '../components/EmptyState'
import ErrorToast from '../components/ErrorToast'
import palette from '../styles/theme'
import { api } from '../api/client'
import type {
  StatsOut,
  DayCount,
  RegionCount,
  HistogramBin,
  SeverityCount,
} from '../api/types'

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  ArcElement,
  Tooltip,
  Legend,
)

function shortDate(iso: string): string {
  return iso.length >= 10 ? iso.slice(5) : iso
}

function severityColor(severity: string | null): string {
  const key = (severity ?? '').trim().toLowerCase()
  if (key === 'high' || key === 'critical') return palette.severity.high
  if (key === 'med' || key === 'medium') return palette.severity.med
  if (key === 'low') return palette.severity.low
  return palette.navy[500]
}

const tooltipOptions = {
  backgroundColor: palette.chart.tooltipBg,
  borderColor: palette.chart.tooltipBorder,
  borderWidth: 1,
  titleColor: palette.navy[100],
  bodyColor: palette.navy[300],
}

function barOptions(): ChartOptions<'bar'> {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 250 },
    plugins: {
      legend: {
        labels: { color: palette.navy[300], usePointStyle: true, boxWidth: 8 },
      },
      tooltip: tooltipOptions,
    },
    scales: {
      x: {
        grid: { color: palette.chart.grid },
        ticks: { color: palette.chart.tick, maxRotation: 45, maxTicksLimit: 12 },
      },
      y: {
        beginAtZero: true,
        grid: { color: palette.chart.grid },
        ticks: { color: palette.chart.tick, precision: 0 },
      },
    },
  }
}

function buildDoughnutOptions(): ChartOptions<'doughnut'> {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 250 },
    cutout: '62%',
    plugins: {
      legend: {
        labels: { color: palette.navy[300], usePointStyle: true, boxWidth: 8 },
      },
      tooltip: tooltipOptions,
    },
  }
}

interface ChartPanelProps {
  title: string
  badge: string
  children: React.ReactNode
}

function ChartPanel({ title, badge, children }: ChartPanelProps) {
  return (
    <section className="panel p-0">
      <div className="panel-header">
        <p className="panel-title">{title}</p>
        <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">
          {badge}
        </span>
      </div>
      <div className="panel-body">{children}</div>
    </section>
  )
}

function SkeletonChart() {
  return (
    <div className="h-64">
      <div className="skeleton h-full w-full rounded" />
    </div>
  )
}

function InlineEmpty({ message }: { message: string }) {
  return (
    <div className="flex h-64 flex-col items-center justify-center gap-2 text-center">
      <p className="font-mono text-xs text-slate-500">{message}</p>
      <p className="text-xs text-slate-600">No data recorded yet.</p>
    </div>
  )
}

/** Guard that a series has at least one non-zero bucket worth plotting. */
function hasCount(rows: { count: number }[]): boolean {
  return rows.length > 0 && rows.some((r) => r.count > 0)
}

function Stats() {
  const [stats, setStats] = useState<StatsOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(false)
    try {
      const { data } = await api.get<StatsOut>('/stats')
      setStats(data)
    } catch {
      setError(true)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const kpis = useMemo(() => {
    const anomalies =
      stats?.anomalies_per_day.reduce((sum, d) => sum + d.count, 0) ?? 0
    const spills =
      stats?.spills_by_region.reduce((sum, r) => sum + r.count, 0) ?? 0
    const alerts =
      stats?.alerts_by_severity?.reduce((sum, a) => sum + a.count, 0) ?? 0
    const peak = stats?.anomalies_per_day.reduce(
      (max, d) => Math.max(max, d.count),
      0,
    )
    return { anomalies, spills, alerts, peak: peak ?? 0 }
  }, [stats])

  const anomaliesChart = useMemo<ChartData<'bar'> | null>(() => {
    const rows: DayCount[] = stats?.anomalies_per_day ?? []
    if (!hasCount(rows)) return null
    return {
      labels: rows.map((r) => shortDate(r.date)),
      datasets: [
        {
          label: 'Anomalies',
          data: rows.map((r) => r.count),
          backgroundColor: `${palette.amber[400]}cc`,
          borderColor: palette.amber[400],
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    }
  }, [stats])

  const spillsChart = useMemo<ChartData<'bar'> | null>(() => {
    const rows: RegionCount[] = stats?.spills_by_region ?? []
    if (!hasCount(rows)) return null
    return {
      labels: rows.map((r) => r.region),
      datasets: [
        {
          label: 'Spill detections',
          data: rows.map((r) => r.count),
          backgroundColor: `${palette.red[500]}aa`,
          borderColor: palette.red[500],
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    }
  }, [stats])

  const histogramChart = useMemo<ChartData<'bar'> | null>(() => {
    const rows: HistogramBin[] = stats?.confidence_histogram ?? []
    if (!hasCount(rows)) return null
    return {
      labels: rows.map((r) => r.bin),
      datasets: [
        {
          label: 'Detections',
          data: rows.map((r) => r.count),
          backgroundColor: `${palette.cyan[400]}99`,
          borderColor: palette.cyan[400],
          borderWidth: 1,
          borderRadius: 4,
        },
      ],
    }
  }, [stats])

  const severityChart = useMemo<ChartData<'doughnut'> | null>(() => {
    const rows: SeverityCount[] = stats?.alerts_by_severity ?? []
    if (!hasCount(rows)) return null
    return {
      labels: rows.map((r) => r.severity ?? 'unknown'),
      datasets: [
        {
          label: 'Alerts',
          data: rows.map((r) => r.count),
          backgroundColor: rows.map((r) => severityColor(r.severity)),
          borderColor: palette.navy[900],
          borderWidth: 2,
        },
      ],
    }
  }, [stats])

  const doughnutOptions = useMemo<ChartOptions<'doughnut'>>(
    () => buildDoughnutOptions(),
    [],
  )

  const KPI_STRIP = [
    { label: 'Anomalies / 14d', value: kpis.anomalies.toLocaleString(), delta: 'from /api/stats', tone: 'text-amber-400' },
    { label: 'Spill detections', value: kpis.spills.toLocaleString(), delta: 'region grid', tone: 'text-red-500' },
    { label: 'Peak anomalies / day', value: kpis.peak.toLocaleString(), delta: 'busiest window', tone: 'text-amber-400' },
    { label: 'Alerts logged', value: kpis.alerts.toLocaleString(), delta: 'by severity', tone: 'text-teal-500' },
  ] as const

  return (
    <PagePlaceholder
      sectionCode="SYS-05 / STATS"
      title="Analytics"
      description="Operational statistics and trend readouts — alert throughput, SAR coverage, and vessel-density posture over time."
      owner="Task 6.7 · Analytics"
      status="in-progress"
    >
      <ErrorToast />

      {/* Headline KPIs — derived from the same payload as the charts */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {KPI_STRIP.map((kpi) => (
          <div key={kpi.label} className="kpi-card">
            <p className="kpi-label">{kpi.label}</p>
            <p className={`kpi-value ${kpi.tone}`}>{kpi.value}</p>
            <p className={`kpi-delta ${kpi.tone}`}>{kpi.delta}</p>
          </div>
        ))}
      </div>

      {error ? (
        <section className="panel mt-6 p-6">
          <p className="text-sm text-red-400">Could not reach the statistics API.</p>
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
        </section>
      ) : loading ? (
        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <ChartPanel title="Anomalies per Day · Last 14 Days" badge="bar">
              <SkeletonChart />
            </ChartPanel>
          </div>
          <ChartPanel title="Alerts by Severity" badge="doughnut">
            <SkeletonChart />
          </ChartPanel>
          <ChartPanel title="Spills by Region" badge="grid 4×4">
            <SkeletonChart />
          </ChartPanel>
          <div className="lg:col-span-2">
            <ChartPanel title="Confidence Histogram" badge="10 bins">
              <SkeletonChart />
            </ChartPanel>
          </div>
        </div>
      ) : stats == null ? (
        <section className="panel mt-6">
          <EmptyState
            title="No statistics yet"
            description="Run the ingestion + detection pipeline to populate the aggregates — empty endpoints are shown here instead of fabricated bars."
          />
        </section>
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <ChartPanel title="Anomalies per Day · Last 14 Days" badge="bar">
              {anomaliesChart ? (
                <div className="h-64">
                  <Bar data={anomaliesChart} options={barOptions()} />
                </div>
              ) : (
                <InlineEmpty message="No anomalies in the last 14 days" />
              )}
            </ChartPanel>
          </div>

          <ChartPanel title="Alerts by Severity" badge="doughnut">
            {severityChart ? (
              <div className="h-64">
                <Doughnut data={severityChart} options={doughnutOptions} />
              </div>
            ) : (
              <InlineEmpty message="No alerts logged" />
            )}
          </ChartPanel>

          <ChartPanel title="Spills by Region" badge="grid 4×4">
            {spillsChart ? (
              <div className="h-64">
                <Bar data={spillsChart} options={barOptions()} />
              </div>
            ) : (
              <InlineEmpty message="No spill detections in the region grid" />
            )}
          </ChartPanel>

          <div className="lg:col-span-2">
            <ChartPanel title="Confidence Histogram" badge="10 bins">
              {histogramChart ? (
                <div className="h-64">
                  <Bar data={histogramChart} options={barOptions()} />
                </div>
              ) : (
                <InlineEmpty message="No confidence scores recorded" />
              )}
            </ChartPanel>
          </div>
        </div>
      )}
    </PagePlaceholder>
  )
}

export default Stats