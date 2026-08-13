import { useMemo } from 'react'
import {
  MapContainer,
  TileLayer,
  CircleMarker,
  Polygon,
  Popup,
  Tooltip,
  LayersControl,
} from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import palette from '../styles/theme'
import {
  MAP_TILE_URL,
  MAP_TILE_ATTRIBUTION,
  MAP_TILE_SUBDOMAINS,
  MAP_TILE_MAX_ZOOM,
} from '../lib/mapTiles'
import type {
  AlertListItem,
  AnomalyOut,
  SpillOut,
  VesselOut,
} from '../api/types'

/**
 * Task 9.3 — Mumbai demo box (backend AIS_BBOX default `17,68,23,76` =
 * South,West,North,East). Centre ≈ (20.0, 72.0). The whole downstream surface
 * (live AIS, SAR scenes, spill detections) is seeded inside this box.
 */
const MUMBAI_CENTER: [number, number] = [20.0, 72.0]
const MUMBAI_ZOOM = 7

/** Collapse GeoJSON footprints into leaflet ring(s): [lat, lon]. */
interface GeoJSONLike {
  type?: string
  coordinates?: unknown
}

/** Marker colour per anomaly state — locked palette. */
const STATE_COLOR: Record<string, string> = {
  normal: palette.teal[500],
  low: palette.teal[500],
  med: palette.amber[400],
  high: palette.red[500],
}

/** A SAR scene returned by GET /api/scenes (footprint is GeoJSON). */
export interface SceneEntry {
  id: string
  title?: string | null
  acquisition_time?: string | null
  footprint?: GeoJSONLike | null
  [k: string]: unknown
}

interface MapPanelProps {
  vessels: VesselOut[]
  anomalies: AnomalyOut[]
  alerts: AlertListItem[]
  spills: SpillOut[]
  scenes: SceneEntry[]
  selectedMmsi: number | null
  onSelectVessel: (mmsi: number) => void
}

const SEVERITY_RANK: Record<string, number> = { high: 3, med: 2, low: 1 }

/** Highest anomaly state for a vessel across live anomalies + alerts. */
function severityFor(
  mmsi: number,
  anomalies: AnomalyOut[],
  alerts: AlertListItem[],
): string {
  let best = 'normal'
  let bestRank = 0
  const consider = (sev: string | null | undefined) => {
    const key = sev?.toLowerCase() ?? ''
    const rank = SEVERITY_RANK[key] ?? 0
    if (rank > bestRank) {
      bestRank = rank
      best = key
    }
  }
  for (const a of anomalies) {
    if (a.vessel_id === mmsi) consider(a.severity)
  }
  for (const a of alerts) {
    if (a.mmsi === mmsi) consider(a.severity)
  }
  return best
}

/** Latest anomaly (highest severity) for a vessel, or null. */
function latestAnomalyFor(
  mmsi: number,
  anomalies: AnomalyOut[],
): AnomalyOut | null {
  let found: AnomalyOut | null = null
  let rank = -1
  for (const a of anomalies) {
    if (a.vessel_id !== mmsi) continue
    const r = SEVERITY_RANK[a.severity?.toLowerCase() ?? ''] ?? 0
    if (r >= rank) {
      rank = r
      found = a
    }
  }
  return found
}

/** Build a dense N-gon "polygon" around a spill centroid for a filled slick. */
function makeSlickPolygon(
  lat: number,
  lon: number,
  radiusM: number,
): [number, number][] {
  const points: [number, number][] = []
  const dLat = radiusM / 111320
  const dLon = radiusM / (111320 * Math.cos((lat * Math.PI) / 180))
  const N = 24
  for (let i = 0; i < N; i += 1) {
    const a = (i / N) * 2 * Math.PI
    points.push([lat + dLat * Math.sin(a), lon + dLon * Math.cos(a)])
  }
  return points
}

/** Convert a GeoJSON Polygon/MultiPolygon footprint to leaflet rings. */
function footprintRings(
  footprint: GeoJSONLike | null | undefined,
): [number, number][][] {
  if (!footprint || typeof footprint !== 'object') return []
  const rings: [number, number][][] = []
  const coords = footprint.coordinates as unknown
  const pushRing = (rawRing: unknown) => {
    if (!Array.isArray(rawRing)) return
    const ring: [number, number][] = []
    for (const c of rawRing) {
      if (Array.isArray(c) && typeof c[0] === 'number' && typeof c[1] === 'number') {
        // GeoJSON is [lon, lat]; leaflet wants [lat, lon].
        ring.push([c[1], c[0]])
      }
    }
    if (ring.length >= 3) rings.push(ring)
  }
  if (footprint.type === 'Polygon' && Array.isArray(coords)) {
    pushRing(coords[0])
  } else if (footprint.type === 'MultiPolygon' && Array.isArray(coords)) {
    for (const poly of coords) {
      if (Array.isArray(poly)) pushRing(poly[0])
    }
  }
  return rings
}

function MapPanel({
  vessels,
  anomalies,
  alerts,
  spills,
  scenes,
  selectedMmsi,
  onSelectVessel,
}: MapPanelProps) {
  // Pre-compute per-vessel state so markers never re-derive it per render and
  // layer toggles stay cheap while positions stream in.
  const stateByMmsi = useMemo(() => {
    const map: Record<number, string> = {}
    for (const v of vessels) map[v.mmsi] = severityFor(v.mmsi, anomalies, alerts)
    return map
  }, [vessels, anomalies, alerts])

  const tracked = vessels.filter(
    (v) =>
      v.lat != null &&
      v.lon != null &&
      Number.isFinite(v.lat) &&
      Number.isFinite(v.lon),
  )

  return (
    <section className="panel overflow-hidden p-0 lg:col-span-2">
      <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
        <p className="panel-title">Live Operations · Mumbai box</p>
        <span className="badge severity-low">
          <span className="badge-dot" />
          {tracked.length} vessels · CARTO dark_matter
        </span>
      </div>

      <div className="h-[560px] w-full">
        <MapContainer
          center={MUMBAI_CENTER}
          zoom={MUMBAI_ZOOM}
          maxZoom={MAP_TILE_MAX_ZOOM}
          className="h-full w-full"
          zoomControl={true}
        >
          <LayersControl position="topright">
            <LayersControl.BaseLayer checked name="Dark basemap (CARTO)">
              <TileLayer
                url={MAP_TILE_URL}
                attribution={MAP_TILE_ATTRIBUTION}
                subdomains={MAP_TILE_SUBDOMAINS}
                maxZoom={MAP_TILE_MAX_ZOOM}
              />
            </LayersControl.BaseLayer>

            <LayersControl.Overlay checked name="Vessel Traffic">
              {tracked.map((v) => {
                const sev = stateByMmsi[v.mmsi] ?? 'normal'
                const color = STATE_COLOR[sev] ?? palette.teal[500]
                const anomaly = latestAnomalyFor(v.mmsi, anomalies)
                const isSelected = v.mmsi === selectedMmsi
                return (
                  <CircleMarker
                    // Severity in the key: leaflet applies pathOptions.className
                    // at path creation only, so a normal→anomaly transition must
                    // remount the marker for the pulse class to appear. Position
                    // streaming (same key) still updates in place — no remount.
                    key={`${v.mmsi}-${sev}`}
                    center={[v.lat as number, v.lon as number]}
                    radius={sev === 'high' ? 9 : isSelected ? 8 : 6}
                    pathOptions={{
                      color,
                      fillColor: color,
                      fillOpacity: 0.7,
                      weight: 2,
                      className: sev !== 'normal' ? 'leaflet-vessel-pulse' : '',
                    }}
                    eventHandlers={{ click: () => onSelectVessel(v.mmsi) }}
                  >
                    <Popup>
                      <div className="min-w-44 text-left text-slate-900">
                        <div className="flex items-center gap-2">
                          <span
                            className="inline-block h-2 w-2 rounded-full"
                            style={{ background: color }}
                          />
                          <p className="text-sm font-semibold">
                            {v.name ?? 'Unknown vessel'}
                          </p>
                        </div>
                        <p className="mt-1 font-mono text-xs text-slate-600">
                          MMSI {v.mmsi}
                        </p>
                        <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
                          <span className="text-slate-500">Speed</span>
                          <span className="font-mono text-slate-800">
                            {v.speed != null ? `${v.speed.toFixed(1)} kn` : '—'}
                          </span>
                          <span className="text-slate-500">Heading</span>
                          <span className="font-mono text-slate-800">
                            {v.heading != null
                              ? `${v.heading.toFixed(0)}°`
                              : v.course != null
                                ? `${v.course.toFixed(0)}° COG`
                                : '—'}
                          </span>
                        </div>
                        {anomaly ? (
                          <p className="mt-2 rounded bg-red-500/10 px-2 py-1 font-mono text-[11px] text-red-600">
                            {anomaly.type} · {anomaly.severity}
                          </p>
                        ) : (
                          <p className="mt-2 text-[11px] text-slate-400">
                            No active anomaly
                          </p>
                        )}
                      </div>
                    </Popup>
                  </CircleMarker>
                )
              })}
            </LayersControl.Overlay>

            <LayersControl.Overlay checked name="Spill Polygons">
              {spills
                .filter((s) => s.lat != null && s.lon != null)
                .map((s) => {
                  const radiusM = s.area_m2
                    ? Math.sqrt(s.area_m2 / Math.PI)
                    : 1500
                  const positions = makeSlickPolygon(
                    s.lat as number,
                    s.lon as number,
                    radiusM,
                  )
                  const confidencePct =
                    s.confidence != null ? Math.round(s.confidence * 100) : null
                  return (
                    <Polygon
                      key={s.id}
                      positions={positions}
                      pathOptions={{
                        color: palette.red[500],
                        weight: 1.5,
                        fillColor: palette.red[500],
                        fillOpacity: 0.3,
                      }}
                    >
                      <Tooltip sticky direction="top">
                        <span className="font-mono text-[11px]">
                          Spill #{s.id}
                          {confidencePct != null ? ` · conf ${confidencePct}%` : ''}
                        </span>
                      </Tooltip>
                    </Polygon>
                  )
                })}
            </LayersControl.Overlay>

            <LayersControl.Overlay checked name="SAR Footprints">
              {scenes.map((scene) =>
                footprintRings(scene.footprint).map((ring, i) => (
                  <Polygon
                    key={`${scene.id}-${i}`}
                    positions={ring}
                    pathOptions={{
                      color: palette.cyan[400],
                      weight: 1.5,
                      dashArray: '6 4',
                      fill: false,
                      fillOpacity: 0,
                    }}
                  >
                    <Tooltip sticky direction="top">
                      <span className="font-mono text-[11px]">SAR {scene.id}</span>
                    </Tooltip>
                  </Polygon>
                )),
              )}
            </LayersControl.Overlay>
          </LayersControl>
        </MapContainer>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 px-5 py-4">
        <span className="map-overlay-pill">
          <span className="h-2 w-2 rounded-full bg-teal-500" /> Normal vessel
        </span>
        <span className="map-overlay-pill">
          <span className="h-2 w-2 rounded-full bg-amber-400" /> Watch (med)
        </span>
        <span className="map-overlay-pill">
          <span className="h-2 w-2 rounded-full bg-red-500" /> Anomaly (high)
        </span>
        <span className="map-overlay-pill">
          <span className="h-2 w-2 rounded-full bg-red-500" /> Spill polygon
        </span>
        <span className="map-overlay-pill">
          <span className="h-2 w-2 rounded-full bg-cyan-400" /> SAR footprint
        </span>
      </div>
    </section>
  )
}

export default MapPanel


