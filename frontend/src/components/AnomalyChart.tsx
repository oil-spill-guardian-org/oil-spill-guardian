import { useEffect, useMemo, useState } from 'react'
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
  type ChartOptions,
  type ChartData,
} from 'chart.js'
import annotationPlugin from 'chartjs-plugin-annotation'
import { Line } from 'react-chartjs-2'
import palette from '../styles/theme'
import { api } from '../api/client'
import type { PositionOut } from '../api/types'

// chartjs-plugin-annotation@3 MUST be registered for Chart.js v4 or the
// anomaly marker silently never renders. Register it once here alongside the
// rest of the scale/element plugins the Line chart needs.
ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
  annotationPlugin,
)

/** Length of the rolling telemetry window plotted by the chart. */
const WINDOW_MINUTES = 60

interface AnomalyChartProps {
  /** MMSI of the vessel whose 60-minute track we chart. */
  mmsi: number
  /** ISO timestamp of the latest anomaly for this vessel (annotation line). */
  anomalyAt?: string | null
  /** Human label for the anomaly line (e.g. "stopped"). */
  anomalyLabel?: string | null
}

/**
 * Task 9.3 — vessel speed (kn) / heading (°) telemetry over the last 60
 * minutes, with a vertical anomaly marker rendered via the annotation plugin.
 * The chart re-fetches the vessel's track whenever `mmsi` changes so the
 * selected vessel always reflects its live history.
 */
function AnomalyChart({ mmsi, anomalyAt, anomalyLabel }: AnomalyChartProps) {
  const [track, setTrack] = useState<PositionOut[]>([])
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    api
      .get<PositionOut[]>(`/vessels/${mmsi}/track`, { params: { limit: 500 } })
      .then(({ data }) => {
        if (!cancelled) setTrack(Array.isArray(data) ? data : [])
      })
      .catch(() => {
        if (!cancelled) setTrack([])
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [mmsi])

  const points = useMemo(() => {
    const cutoff = Date.now() - WINDOW_MINUTES * 60 * 1000
    const onTime = track.filter(
      (p) => !p.recorded_at || new Date(p.recorded_at).getTime() >= cutoff,
    )
    // Always plot something: fall back to the freshest 60 points if timestamps
    // are missing or the window is nearly empty.
    const source =
      onTime.length >= 2 ? onTime : track.length > 0 ? track.slice(-60) : []
    return source.map((p) => ({ ...p }))
  }, [track])

  // Index of the track point nearest the anomaly timestamp — the annotation
  // line lands here.
  const anomalyIndex = useMemo(() => {
    if (!anomalyAt) return null
    const target = new Date(anomalyAt).getTime()
    // Scan from the end (most recent) for the first point at-or-after target
    // so the line marks exactly when the anomaly fired.
    for (let i = points.length - 1; i >= 0; i -= 1) {
      const t = points[i].recorded_at
        ? new Date(points[i].recorded_at).getTime()
        : null
      if (t === null) continue
      if (t >= target) return i
    }
    return points.length > 0 ? points.length - 1 : null
  }, [anomalyAt, points])

  const data = useMemo<ChartData<'line'>>(() => {
    const labels = points.map((p) => {
      if (!p.recorded_at) return ''
      const d = new Date(p.recorded_at)
      return `${String(d.getUTCHours()).padStart(2, '0')}:${String(
        d.getUTCMinutes(),
      ).padStart(2, '0')}`
    })
    return {
      labels,
      datasets: [
        {
          label: 'Speed (kn)',
          data: points.map((p) => p.speed ?? null),
          borderColor: palette.cyan[400],
          backgroundColor: `${palette.cyan[400]}22`,
          pointRadius: 0,
          borderWidth: 2,
          tension: 0.3,
          yAxisID: 'y',
        },
        {
          label: 'Heading (°)',
          data: points.map((p) => p.heading ?? p.course ?? null),
          borderColor: palette.amber[400],
          backgroundColor: `${palette.amber[400]}22`,
          pointRadius: 0,
          borderWidth: 2,
          borderDash: [6, 4],
          tension: 0.3,
          yAxisID: 'y1',
        },
      ],
    }
  }, [points])

  const options = useMemo<ChartOptions<'line'>>(() => {
    const annotation =
      anomalyIndex === null
        ? {}
        : {
            // chartjs-plugin-annotation@3 shape: plugins.annotation.annotations
            annotations: {
              anomalyEvent: {
                type: 'line' as const,
                scaleID: 'x' as const,
                value: anomalyIndex,
                borderColor: palette.red[500],
                borderWidth: 2,
                borderDash: [6, 4],
                label: {
                  display: true,
                  content: anomalyLabel || 'Anomaly',
                  position: 'start' as const,
                  backgroundColor: palette.navy[900],
                  color: palette.red[500],
                  font: { weight: 'bold' as const, size: 10 },
                },
              },
            },
          }
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 200 },
      plugins: {
        legend: {
          labels: { color: palette.navy[300], usePointStyle: true, boxWidth: 8 },
        },
        tooltip: {
          backgroundColor: palette.chart.tooltipBg,
          borderColor: palette.chart.tooltipBorder,
          borderWidth: 1,
          titleColor: palette.navy[100],
          bodyColor: palette.navy[300],
        },
        annotation,
      },
      scales: {
        x: {
          grid: { color: palette.chart.grid },
          ticks: { color: palette.chart.tick, maxTicksLimit: 8 },
        },
        y: {
          position: 'left' as const,
          title: { display: true, text: 'kn', color: palette.navy[400] },
          grid: { color: palette.chart.grid },
          ticks: { color: palette.chart.tick },
        },
        y1: {
          position: 'right' as const,
          min: 0,
          max: 360,
          title: { display: true, text: '°', color: palette.navy[400] },
          grid: { drawOnChartArea: false },
          ticks: { color: palette.chart.tick },
        },
      },
    }
  }, [anomalyIndex, anomalyLabel])

  return (
    <div className="h-64">
      {points.length >= 2 ? (
        <Line data={data} options={options} />
      ) : (
        <div className="flex h-full flex-col items-center justify-center gap-2 text-center">
          <p className="font-mono text-xs text-slate-500">
            {loading ? 'Loading telemetry…' : 'No 60-min track available'}
          </p>
          {!loading && points.length === 0 && (
            <p className="text-xs text-slate-600">Track API not reachable</p>
          )}
        </div>
      )}
    </div>
  )
}

export default AnomalyChart
