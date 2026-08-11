import { MapContainer, Marker, Popup, TileLayer } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import PagePlaceholder from '../components/PagePlaceholder'
import { markerDivIcon } from '../lib/leafletIcons'
import type { MarkerKind } from '../lib/leafletIcons'
import {
  MAP_TILE_URL,
  MAP_TILE_ATTRIBUTION,
  MAP_TILE_SUBDOMAINS,
  MAP_TILE_MAX_ZOOM,
  MAP_DEFAULT_CENTER,
  MAP_DEFAULT_ZOOM,
} from '../lib/mapTiles'

interface OpsMarker {
  id: string
  kind: MarkerKind
  pos: [number, number]
  title: string
}

// Task 9.2: markers placed on the branded palette SVG icons (Task 6.3 overlay).
const OPERATIONAL_MARKERS: OpsMarker[] = [
  {
    id: 'spill-1',
    kind: 'oil-slick',
    pos: [4.6, -1.66],
    title: 'Spill-like anomaly (S1 VV/VH) — severity high',
  },
  {
    id: 'alert-7',
    kind: 'alert',
    pos: [4.615, -1.63],
    title: 'Alert #7 — Spill-like anomaly, confidence 0.93',
  },
  {
    id: 'tanker-1',
    kind: 'tanker',
    pos: [4.52, -1.56],
    title: 'Tanker MT Oceanus — AIS live (MMSI 636019412)',
  },
  {
    id: 'vessel-1',
    kind: 'vessel',
    pos: [4.4, -1.42],
    title: 'Fishing vessel MFV Delta Star (MMSI 667001203)',
  },
  {
    id: 'radar-1',
    kind: 'radar',
    pos: [4.3, -1.74],
    title: 'Coastal radar / RCC watch station',
  },
  {
    id: 'anchor-1',
    kind: 'anchor',
    pos: [4.98, -1.3],
    title: 'Roadstead anchorage',
  },
]

function MapView() {
  return (
    <PagePlaceholder
      sectionCode="SYS-02 / MAP"
      title="Operations Map"
      description="Live tactical view — CARTO dark_matter base with spill polygons, SAR tracks, and vessel traffic overlays."
      owner="Task 6.3 · Map View"
      status="in-progress"
    >
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Map canvas */}
        <section className="panel overflow-hidden p-0 lg:col-span-2">
          <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
            <p className="panel-title">dark_all · Gulf of Guinea</p>
            <span className="badge severity-low">
              <span className="badge-dot" />
              CARTO dark_matter
            </span>
          </div>
          <div className="h-[480px] w-full">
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
              {OPERATIONAL_MARKERS.map((m) => (
                <Marker key={m.id} position={m.pos} icon={markerDivIcon({ kind: m.kind })}>
                  <Popup>{m.title}</Popup>
                </Marker>
              ))}
            </MapContainer>
          </div>
          <div className="flex flex-wrap items-center gap-2 border-t border-slate-800 px-5 py-4">
            <span className="map-overlay-pill">
              <span className="h-2 w-2 rounded-full bg-red-500" />
              Spill polygon
            </span>
            <span className="map-overlay-pill">
              <span className="h-2 w-2 rounded-full bg-amber-400" />
              Watch zone
            </span>
            <span className="map-overlay-pill">
              <span className="h-2 w-2 rounded-full bg-teal-500" />
              SAR track
            </span>
            <span className="map-overlay-pill">
              <span className="h-2 w-2 rounded-full bg-cyan-400" />
              SAR active
            </span>
          </div>
        </section>

        {/* Layer control */}
        <section className="panel">
          <div className="panel-header">
            <p className="panel-title">Overlay Layers</p>
          </div>
          <div className="panel-body space-y-4">
            {[
              { label: 'Vessel Traffic (AIS)', state: 'on', tone: 'text-cyan-400' },
              { label: 'Spill Polygons', state: 'on', tone: 'text-red-500' },
              { label: 'Watch Zones', state: 'on', tone: 'text-amber-400' },
              { label: 'SAR Tracks', state: 'on', tone: 'text-teal-500' },
              { label: 'Scene Footprints', state: 'off', tone: 'text-slate-500' },
            ].map((layer) => (
              <div key={layer.label} className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <span className={`h-2 w-2 rounded-full ${layer.tone}`} />
                  <span className="text-sm text-slate-300">{layer.label}</span>
                </div>
                <span
                  className={`badge ${
                    layer.state === 'on'
                      ? 'border-slate-700 bg-slate-800/60 text-slate-300'
                      : 'border-slate-800 bg-navy-950 text-slate-600'
                  }`}
                >
                  {layer.state}
                </span>
              </div>
            ))}
            <div className="flex items-center justify-between border-t border-slate-800 pt-4">
              <span className="text-sm text-slate-400">Center</span>
              <span className="font-mono text-xs text-slate-500">
                4.5000 N · 1.5000 W
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-sm text-slate-400">Zoom</span>
              <span className="font-mono text-xs text-slate-500">L6</span>
            </div>
          </div>
        </section>
      </div>
    </PagePlaceholder>
  )
}

export default MapView
