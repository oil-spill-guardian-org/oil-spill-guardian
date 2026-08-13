import { useEffect, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import MapPanel from '../components/MapPanel'
import type { SceneEntry } from '../components/MapPanel'
import AlertCard from '../components/AlertCard'
import AnomalyChart from '../components/AnomalyChart'
import { useVessels } from '../hooks/useVessels'
import { useAlerts } from '../hooks/useAlerts'
import { api } from '../api/client'
import type { AnomalyOut, SpillOut } from '../api/types'

/**
 * SYS-02 / MAP — the demo centerpiece (Task 9.3).
 *
 * Composes the live map (moving vessel markers, pulsing anomalies, togglable
 * SAR + spill overlays) with an alert feed and a per-vessel 60-minute
 * speed/heading telemetry chart. Vessels/positions stream in through the app
 * store (WebSocket in App.tsx); anomalies, spills and SAR footprints are
 * hydrated here.
 */
function MapView() {
  const vessels = useVessels()
  const alerts = useAlerts()

  const [anomalies, setAnomalies] = useState<AnomalyOut[]>([])
  const [spills, setSpills] = useState<SpillOut[]>([])
  const [scenes, setScenes] = useState<SceneEntry[]>([])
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
    api
      .get<{ count: number; scenes: SceneEntry[] }>('/scenes')
      .then(({ data }) => {
        if (!cancelled) setScenes(Array.isArray(data.scenes) ? data.scenes : [])
      })
      .catch(() => {
        /* no cached SAR scenes */
      })
    return () => {
      cancelled = true
    }
  }, [])

  // Default the telemetry panel to the first available vessel so the demo
  // never stares at an empty chart.
  useEffect(() => {
    if (selectedMmsi === null && vessels.length > 0) {
      setSelectedMmsi(vessels[0].mmsi)
    }
  }, [vessels, selectedMmsi])

  const selectedVessel = vessels.find((v) => v.mmsi === selectedMmsi) ?? null

  // Latest (highest-severity) anomaly for the selected vessel — feeds both the
  // chart annotation line and the panel badge.
  const selectedAnomaly = (() => {
    if (selectedMmsi === null) return null
    let found: AnomalyOut | null = null
    let rank = -1
    for (const a of anomalies) {
      if (a.vessel_id !== selectedMmsi) continue
      const r =
        a.severity === 'high' ? 3 : a.severity === 'med' ? 2 : a.severity === 'low' ? 1 : 0
      if (r >= rank) {
        rank = r
        found = a
      }
    }
    return found
  })()

  return (
    <PagePlaceholder
      sectionCode="SYS-02 / MAP"
      title="Operations Map"
      description="Live tactical view — real-time vessel traffic with pulsing anomaly markers, spill polygons and SAR footprints, plus a per-vessel 60-minute telemetry readout."
      owner="Task 9.3 · Live Map"
      status="in-progress"
    >
      <div className="grid gap-6 lg:grid-cols-3">
        <MapPanel
          vessels={vessels}
          anomalies={anomalies}
          alerts={alerts}
          spills={spills}
          scenes={scenes}
          selectedMmsi={selectedMmsi}
          onSelectVessel={setSelectedMmsi}
        />

        <div className="space-y-6">
          {/* Live alert feed */}
          <section className="panel p-0">
            <div className="panel-header">
              <p className="panel-title">Live Alerts</p>
              <span className="badge severity-med">
                <span className="badge-dot" />
                {alerts.length}
              </span>
            </div>
            <div className="max-h-72 space-y-2 overflow-y-auto p-3">
              {alerts.length > 0 ? (
                alerts.slice(0, 8).map((alert) => (
                  <AlertCard
                    key={alert.id}
                    alert={alert}
                    selected={
                      alert.mmsi != null && alert.mmsi === selectedMmsi
                    }
                    onSelect={
                      alert.mmsi != null
                        ? () => setSelectedMmsi(alert.mmsi ?? null)
                        : undefined
                    }
                  />
                ))
              ) : (
                <p className="px-2 py-6 text-center text-xs text-slate-500">
                  No live alerts — waiting for the feed…
                </p>
              )}
            </div>
          </section>

          {/* Per-vessel telemetry */}
          <section className="panel p-0">
            <div className="panel-header">
              <p className="panel-title">60-min Telemetry</p>
              <span className="font-mono text-xs text-slate-400">
                {selectedVessel ? `MMSI ${selectedVessel.mmsi}` : '—'}
              </span>
            </div>
            <div className="panel-body">
              {selectedAnomaly ? (
                <p className="mb-3 inline-flex items-center gap-2 rounded-md bg-red-500/10 px-2 py-1 font-mono text-[11px] text-red-400">
                  <span className="h-1.5 w-1.5 rounded-full bg-red-500" />
                  {selectedAnomaly.type} · {selectedAnomaly.severity}
                </p>
              ) : (
                <p className="mb-3 inline-flex items-center gap-2 rounded-md bg-teal-500/10 px-2 py-1 font-mono text-[11px] text-teal-400">
                  <span className="h-1.5 w-1.5 rounded-full bg-teal-500" />
                  nominal
                </p>
              )}
              {selectedMmsi !== null ? (
                <AnomalyChart
                  mmsi={selectedMmsi}
                  anomalyAt={selectedAnomaly?.detected_at ?? null}
                  anomalyLabel={selectedAnomaly?.type ?? null}
                />
              ) : (
                <p className="py-8 text-center text-xs text-slate-500">
                  Select a vessel on the map to view its telemetry.
                </p>
              )}
            </div>
          </section>
        </div>
      </div>
    </PagePlaceholder>
  )
}

export default MapView

