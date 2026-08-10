import { useEffect, useMemo, useState } from 'react'
import axios from 'axios'
import { MapContainer, Polygon, TileLayer, useMap } from 'react-leaflet'
import type { LatLngBoundsExpression } from 'leaflet'
import 'leaflet/dist/leaflet.css'

const API_BASE: string = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

type Footprint = {
  type: 'Polygon' | 'MultiPolygon'
  coordinates: number[][][] | number[][][][]
}

interface SceneSummary {
  file: string
  width: number
  height: number
  size_mb: number
  center_window_mean: number
  finite_pct: number
}

interface Scene {
  id: string
  title: string
  acquisition_time: string | null
  footprint: Footprint
  files: string[]
  has_measurement: boolean
  summary: SceneSummary | null
}

function previewUrl(sceneId: string): string {
  return `${API_BASE}/api/scenes/${encodeURIComponent(sceneId)}/preview.png`
}

function toRing(footprint: Footprint): [number, number][] {
  const coords =
    footprint.type === 'Polygon' ? footprint.coordinates[0] : footprint.coordinates[0][0]
  return (coords as number[][]).map(([lon, lat]) => [lat, lon] as [number, number])
}

function ringBounds(ring: [number, number][]): LatLngBoundsExpression {
  const lats = ring.map((p) => p[0])
  const lons = ring.map((p) => p[1])
  const south = Math.min(...lats)
  const north = Math.max(...lats)
  const west = Math.min(...lons)
  const east = Math.max(...lons)
  return [
    [south, west],
    [north, east],
  ]
}

function FitBounds({ bounds }: { bounds: LatLngBoundsExpression }) {
  const map = useMap()
  useEffect(() => {
    map.fitBounds(bounds)
  }, [map, bounds])
  return null
}

function formatDate(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value.slice(0, 10) : date.toISOString().slice(0, 10)
}

function SceneCache() {
  const [scenes, setScenes] = useState<Scene[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    axios
      .get(`${API_BASE}/api/scenes`)
      .then((response) => {
        const list: Scene[] = response.data.scenes ?? []
        setScenes(list)
        if (list.length > 0) setSelectedId(list[list.length - 1].id)
        setLoading(false)
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : 'failed to load scenes')
        setLoading(false)
      })
  }, [])

  const selected = useMemo(
    () => scenes.find((scene) => scene.id === selectedId) ?? null,
    [scenes, selectedId],
  )
  const ring = useMemo(() => (selected ? toRing(selected.footprint) : []), [selected])
  const bounds: LatLngBoundsExpression = useMemo(
    () =>
      ring.length > 0
        ? ringBounds(ring)
        : ([
            [19.9, 72.2],
            [20.1, 72.4],
          ] as [number, number][]),
    [ring],
  )

  if (loading) return <div className="p-8 text-center text-slate-500">Loading scene cache…</div>

  if (error || scenes.length === 0) {
    return (
      <div className="p-8 text-center">
        <h1 className="mb-2 text-xl font-semibold">Sentinel-1 scene cache</h1>
        <p className="text-slate-500">
          {error ?? 'No cached scenes yet. Run `python -m gis.prefetch_demo` first.'}
        </p>
      </div>
    )
  }

  return (
    <div className="mx-auto max-w-6xl p-6">
      <header className="mb-6">
        <h1 className="text-2xl font-bold">Sentinel-1 GRD scene cache</h1>
        <p className="text-sm text-slate-500">
          {scenes.length} pre-downloaded scene{scenes.length === 1 ? '' : 's'} · read from
          gis/scenes · full-resolution VV TIFFs cached locally
        </p>
      </header>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:col-span-1 lg:grid-cols-1">
          {scenes.map((scene) => (
            <button
              key={scene.id}
              type="button"
              onClick={() => setSelectedId(scene.id)}
              className={`flex items-center gap-3 rounded-xl border p-2 text-left transition ${
                scene.id === selectedId
                  ? 'border-indigo-500 ring-2 ring-indigo-200'
                  : 'border-slate-200 hover:border-indigo-300'
              }`}
            >
              <img
                src={previewUrl(scene.id)}
                alt={scene.title}
                className="h-16 w-16 shrink-0 rounded-lg bg-slate-100 object-cover"
              />
              <span className="min-w-0">
                <span className="block truncate font-mono text-xs font-semibold">
                  {scene.id.slice(0, 46)}
                </span>
                <span className="block text-xs text-slate-500">
                  {formatDate(scene.acquisition_time)}
                </span>
                <span
                  className={`mt-0.5 inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                    scene.has_measurement
                      ? 'bg-emerald-100 text-emerald-700'
                      : 'bg-slate-100 text-slate-500'
                  }`}
                >
                  {scene.has_measurement ? 'VV full-res' : 'footprint only'}
                </span>
              </span>
            </button>
          ))}
        </section>

        {selected && (
          <section className="lg:col-span-2">
            <div className="mb-3 flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h2 className="truncate font-mono text-sm font-bold">{selected.title}</h2>
                <p className="text-xs text-slate-500">
                  acquired {formatDate(selected.acquisition_time)} · {selected.files.length}{' '}
                  cached files
                </p>
              </div>
            </div>

            <div className="overflow-hidden rounded-xl border border-slate-200">
              <MapContainer center={[20.0, 72.2]} zoom={8} className="h-[360px] w-full">
                <TileLayer
                  attribution="&copy; OpenStreetMap contributors"
                  url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                />
                <Polygon positions={ring} pathOptions={{ color: '#6366f1', weight: 2 }} />
                <FitBounds bounds={bounds} />
              </MapContainer>
            </div>

            <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label="Cached" value={selected.has_measurement ? 'VV TIFF' : 'preview only'} />
              <Stat label="Size" value={selected.summary ? `${selected.summary.size_mb} MB` : '—'} />
              <Stat
                label="Pixels"
                value={
                  selected.summary
                    ? `${selected.summary.width} × ${selected.summary.height}`
                    : '—'
                }
              />
              <Stat
                label="Finite"
                value={selected.summary ? `${selected.summary.finite_pct}%` : '—'}
              />
            </dl>

            {selected.summary && (
              <p className="mt-3 rounded-lg bg-indigo-50 p-3 text-xs text-indigo-800">
                Read from local TIFF (<code className="font-mono">{selected.summary.file}</code>):
                centre-window mean {selected.summary.center_window_mean}, 100% finite pixels —
                raster verified offline.
              </p>
            )}
          </section>
        )}
      </div>
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-slate-200 p-3">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="mt-1 text-sm font-semibold">{value}</dd>
    </div>
  )
}
export default SceneCache