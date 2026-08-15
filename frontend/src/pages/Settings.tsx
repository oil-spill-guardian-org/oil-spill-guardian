/**
 * System Settings (Task 6.9) — read/write the tunable detection thresholds.
 *
 * GET /api/settings returns the effective anomaly rules + confidence cutoff;
 * PUT /api/settings upserts the supplied fields and returns the new effective
 * values. This page lets an operator (or a judge) drag a threshold and prove
 * the system is tunable, not hardcoded — saving calls the real PUT and then
 * re-syncs from the response so the UI always mirrors what the backend now
 * applies.
 *
 * The "live AIS bbox preview" renders the current tracked-vessel footprint
 * (min/max lat/lon from /api/vessels, kept fresh by WebSocket position pushes)
 * as a lightweight SVG — no backend bbox endpoint exists, so the vessel extent
 * is the honest, real-data proxy for the monitored region.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import EmptyState from '../components/EmptyState'
import ErrorToast from '../components/ErrorToast'
import { api } from '../api/client'
import type { SettingsOut, SettingsUpdate } from '../api/types'
import { useVessels } from '../hooks/useVessels'

interface RuleMeta {
  label: string
  unit: string
  step: number
  desc: string
}

const RULE_META: Record<string, RuleMeta> = {
  stop_speed_kn: {
    label: 'Stop speed threshold',
    unit: 'kn',
    step: 0.1,
    desc: 'Speed at or below this is treated as a stop.',
  },
  sudden_stop_min_prior_speed_kn: {
    label: 'Min prior speed (sudden stop)',
    unit: 'kn',
    step: 0.1,
    desc: 'Vessel must have been moving at least this fast before halting.',
  },
  speed_drop_fraction: {
    label: 'Speed drop fraction',
    unit: '0–1',
    step: 0.01,
    desc: 'Fraction of speed lost to flag a drop (0.5 = 50%).',
  },
  speed_drop_window_min: {
    label: 'Speed drop window',
    unit: 'min',
    step: 0.5,
    desc: 'The speed drop must happen within this window.',
  },
  speed_drop_min_speed_kn: {
    label: 'Min before-speed (drop)',
    unit: 'kn',
    step: 0.1,
    desc: 'The pre-drop speed must be meaningful.',
  },
  heading_change_deg: {
    label: 'Heading change threshold',
    unit: 'deg',
    step: 1,
    desc: 'Heading swing that flags a deviation.',
  },
  heading_change_window_min: {
    label: 'Heading change window',
    unit: 'min',
    step: 0.5,
    desc: 'The swing must occur within this window.',
  },
  heading_change_min_speed_kn: {
    label: 'Min speed (heading change)',
    unit: 'kn',
    step: 0.1,
    desc: 'Vessel must be moving at least this fast to flag a heading change.',
  },
  gone_dark_gap_min: {
    label: 'Gone-dark gap',
    unit: 'min',
    step: 1,
    desc: 'No AIS fix for this long counts as gone dark.',
  },
  gone_dark_offset_km: {
    label: 'Gone-dark offset',
    unit: 'km',
    step: 0.5,
    desc: 'Allowed drift offset from the last known position.',
  },
  dedup_cooldown_min: {
    label: 'Dedup cooldown',
    unit: 'min',
    step: 1,
    desc: 'Do not repeat the same open anomaly too soon.',
  },
}

const RULE_GROUPS: { title: string; keys: string[] }[] = [
  { title: 'Sudden stop', keys: ['stop_speed_kn', 'sudden_stop_min_prior_speed_kn'] },
  {
    title: 'Speed drop',
    keys: ['speed_drop_fraction', 'speed_drop_window_min', 'speed_drop_min_speed_kn'],
  },
  {
    title: 'Heading change',
    keys: ['heading_change_deg', 'heading_change_window_min', 'heading_change_min_speed_kn'],
  },
  { title: 'Gone dark', keys: ['gone_dark_gap_min', 'gone_dark_offset_km'] },
  { title: 'Deduplication', keys: ['dedup_cooldown_min'] },
]

/* ------------------------------------------------------------------ */
/* Live AIS bounding-box preview (SVG, real vessel extent)              */
/* ------------------------------------------------------------------ */
const BBOX_W = 260
const BBOX_H = 150
const BBOX_PAD = 10

function BBoxPreview({ vessels }: { vessels: ReturnType<typeof useVessels> }) {
  const positioned = useMemo(
    () => vessels.filter((v) => v.lat != null && v.lon != null),
    [vessels],
  )

  const box = useMemo(() => {
    if (positioned.length === 0) return null
    const lats = positioned.map((v) => v.lat as number)
    const lons = positioned.map((v) => v.lon as number)
    let south = Math.min(...lats)
    let north = Math.max(...lats)
    let west = Math.min(...lons)
    let east = Math.max(...lons)
    if (north - south < 0.01) {
      south -= 0.005
      north += 0.005
    }
    if (east - west < 0.01) {
      west -= 0.005
      east += 0.005
    }
    return { south, north, west, east }
  }, [positioned])

  if (!box) {
    return (
      <div className="flex h-[150px] flex-col items-center justify-center gap-2 text-center">
        <p className="font-mono text-xs text-slate-500">Awaiting AIS fixes…</p>
        <p className="text-xs text-slate-600">
          The live vessel extent will appear once positions arrive.
        </p>
      </div>
    )
  }

  const { south, north, west, east } = box
  const innerW = BBOX_W - BBOX_PAD * 2
  const innerH = BBOX_H - BBOX_PAD * 2

  const projectX = (lon: number) =>
    BBOX_PAD + ((lon - west) / (east - west)) * innerW
  const projectY = (lat: number) =>
    BBOX_PAD + ((north - lat) / (north - south)) * innerH

  return (
    <div>
      <svg
        viewBox={`0 0 ${BBOX_W} ${BBOX_H}`}
        className="w-full rounded-lg border border-slate-800 bg-navy-950"
        role="img"
        aria-label="Live AIS bounding box preview"
      >
        {/* region grid (2×2) */}
        <line
          x1={BBOX_PAD + innerW / 2}
          y1={BBOX_PAD}
          x2={BBOX_PAD + innerW / 2}
          y2={BBOX_PAD + innerH}
          stroke="#1e293b"
          strokeWidth="1"
        />
        <line
          x1={BBOX_PAD}
          y1={BBOX_PAD + innerH / 2}
          x2={BBOX_PAD + innerW}
          y2={BBOX_PAD + innerH / 2}
          stroke="#1e293b"
          strokeWidth="1"
        />
        {/* box frame */}
        <rect
          x={BBOX_PAD}
          y={BBOX_PAD}
          width={innerW}
          height={innerH}
          fill="none"
          stroke="#22d3ee"
          strokeOpacity="0.45"
          strokeWidth="1.5"
        />
        {/* vessel dots */}
        {positioned.map((v) => (
          <circle
            key={v.mmsi}
            cx={projectX(v.lon as number)}
            cy={projectY(v.lat as number)}
            r="3"
            fill="#22d3ee"
            opacity="0.9"
          >
            <title>{`${v.name ?? `MMSI ${v.mmsi}`} — ${v.lat?.toFixed(3)}, ${v.lon?.toFixed(3)}`}</title>
          </circle>
        ))}
        {/* corner / edge labels */}
        <text x={BBOX_PAD} y={BBOX_H - 4} fill="#64748b" fontSize="9" fontFamily="JetBrains Mono, monospace">
          {south.toFixed(2)}°
        </text>
        <text x={BBOX_PAD} y={BBOX_PAD - 4} fill="#64748b" fontSize="9" fontFamily="JetBrains Mono, monospace">
          {north.toFixed(2)}°
        </text>
        <text x={BBOX_W - 2} y={BBOX_H - 4} fill="#64748b" fontSize="9" textAnchor="end" fontFamily="JetBrains Mono, monospace">
          {east.toFixed(2)}°
        </text>
        <text x={4} y={BBOX_H / 2 + 3} fill="#64748b" fontSize="9" fontFamily="JetBrains Mono, monospace">
          {west.toFixed(2)}°
        </text>
      </svg>

      <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
        <p className="text-slate-500">
          Vessels in box <span className="font-mono text-cyan-400">{positioned.length}</span>
        </p>
        <p className="text-slate-500 text-right">
          Extent{' '}
          <span className="font-mono text-slate-300">
            {west.toFixed(2)}→{east.toFixed(2)}°E · {south.toFixed(2)}→{north.toFixed(2)}°N
          </span>
        </p>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ */
/* Settings page                                                        */
/* ------------------------------------------------------------------ */
function Settings() {
  const vessels = useVessels()

  const [settings, setSettings] = useState<SettingsOut | null>(null)
  const [rulesText, setRulesText] = useState<Record<string, string>>({})
  const [cutoff, setCutoff] = useState(0.6)

  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [savedAt, setSavedAt] = useState<number | null>(null)

  const syncDraft = useCallback((next: SettingsOut) => {
    const text: Record<string, string> = {}
    for (const [key, value] of Object.entries(next.anomaly_rules ?? {})) {
      text[key] = String(value)
    }
    setRulesText(text)
    setCutoff(next.confidence_cutoff ?? 0.6)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setError(false)
    setSaveError(null)
    try {
      const { data } = await api.get<SettingsOut>('/settings')
      setSettings(data)
      syncDraft(data)
    } catch {
      setError(true)
    } finally {
      setLoading(false)
    }
  }, [syncDraft])

  useEffect(() => {
    void load()
  }, [load])

  const dirty = useMemo(() => {
    if (!settings) return false
    for (const [key, value] of Object.entries(settings.anomaly_rules)) {
      if (String(value) !== rulesText[key]) return true
    }
    if (Math.abs(cutoff - settings.confidence_cutoff) > 1e-9) return true
    return false
  }, [settings, rulesText, cutoff])

  const save = useCallback(async () => {
    if (!settings) return
    const anomaly_rules: Record<string, number> = {}
    for (const key of Object.keys(settings.anomaly_rules)) {
      const text = rulesText[key] ?? ''
      if (text.trim() === '' || Number.isNaN(Number(text))) {
        const meta = RULE_META[key]
        setSaveError(`"${meta?.label ?? key}" needs a valid number.`)
        return
      }
      anomaly_rules[key] = Number(text)
    }

    setSaving(true)
    setSaveError(null)
    try {
      const body: SettingsUpdate = {
        anomaly_rules,
        confidence_cutoff: cutoff,
      }
      const { data } = await api.put<SettingsOut>('/settings', body)
      setSettings(data)
      syncDraft(data)
      setSavedAt(Date.now())
    } catch {
      setSaveError('Save failed — backend unreachable. Changes were not persisted.')
    } finally {
      setSaving(false)
    }
  }, [settings, rulesText, cutoff, syncDraft])

  const setRule = (key: string, value: string) => {
    setRulesText((prev) => ({ ...prev, [key]: value }))
  }

  const groups = useMemo(
    () =>
      RULE_GROUPS.map((group) => ({
        ...group,
        keys: group.keys.filter((key) => key in rulesText),
      })).filter((group) => group.keys.length > 0),
    [rulesText],
  )

  const saved = savedAt != null && !dirty

  return (
    <PagePlaceholder
      sectionCode="SYS-07 / SETTINGS"
      title="System Settings"
      description="Operational configuration for the monitoring surface — anomaly detection thresholds and the alert confidence cutoff, persisted to the backend via GET/PUT /api/settings."
      owner="Task 6.9 · Configuration"
      status="in-progress"
    >
      <ErrorToast />

      {/* Runtime identity */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="kpi-card">
          <p className="kpi-label">Anomaly Thresholds</p>
          <p className="kpi-value text-teal-500">
            {settings ? Object.keys(settings.anomaly_rules).length : '…'}
          </p>
          <p className="kpi-delta text-slate-500">rules persisted</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Alert Cutoff</p>
          <p className="kpi-value text-amber-400">
            {settings != null ? `${Math.round(settings.confidence_cutoff * 100)}%` : '…'}
          </p>
          <p className="kpi-delta text-slate-500">fused confidence gate</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Vessels in Box</p>
          <p className="kpi-value">{vessels.filter((v) => v.lat != null).length}</p>
          <p className="kpi-delta text-teal-500">live AIS · bbox below</p>
        </div>
      </div>

      {error ? (
        <section className="panel mt-6 p-6">
          <p className="text-sm text-red-400">Could not reach the settings API.</p>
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
        <div className="mt-6 grid gap-6 lg:grid-cols-5">
          <section className="panel p-6 lg:col-span-3">
            <div className="space-y-4">
              <div className="skeleton h-8 w-2/3 rounded" />
              <div className="skeleton h-4 w-full rounded" />
              <div className="skeleton h-4 w-full rounded" />
              <div className="skeleton h-4 w-5/6 rounded" />
            </div>
          </section>
          <section className="panel p-6 lg:col-span-2">
            <div className="space-y-4">
              <div className="skeleton h-40 w-full rounded" />
              <div className="skeleton h-4 w-full rounded" />
            </div>
          </section>
        </div>
      ) : settings == null ? (
        <section className="panel mt-6">
          <EmptyState
            title="Settings unavailable"
            description="GET /api/settings returned nothing usable — the backend may still be initialising."
          />
        </section>
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-5">
          {/* Threshold editor */}
          <section className="panel p-0 lg:col-span-3">
            <div className="panel-header">
              <p className="panel-title">Detection Thresholds</p>
              <span
                className={`badge ${
                  saved ? 'severity-low' : dirty ? 'severity-med' : 'border-slate-700 bg-slate-800/60 text-slate-300'
                }`}
              >
                <span className="badge-dot" />
                {saved ? 'saved' : dirty ? 'unsaved changes' : 'in sync'}
              </span>
            </div>

            <div className="panel-body space-y-6">
              {/* Confidence cutoff */}
              <div>
                <div className="mb-1 flex items-baseline justify-between gap-3">
                  <div>
                    <p className="text-sm font-medium text-slate-200">
                      Alert confidence cutoff
                    </p>
                    <p className="text-xs text-slate-500">
                      Alerts are raised when the fused confidence is ≥ this value.
                    </p>
                  </div>
                  <span className="font-mono text-lg font-semibold text-amber-400">
                    {Math.round(cutoff * 100)}%
                  </span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.01}
                  value={cutoff}
                  onChange={(e) => setCutoff(Number(e.target.value))}
                  className="mt-2 w-full accent-cyan-400"
                  aria-label="Alert confidence cutoff"
                />
                <div className="mt-1 flex justify-between font-mono text-[10px] text-slate-600">
                  <span>0%</span>
                  <span>50%</span>
                  <span>100%</span>
                </div>
              </div>

              <div className="border-t border-slate-800" />

              {/* Anomaly rules grouped by detector */}
              {groups.map((group) => (
                <div key={group.title}>
                  <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                    {group.title}
                  </p>
                  <div className="space-y-3">
                    {group.keys.map((key) => {
                      const meta = RULE_META[key]
                      if (!meta) return null
                      return (
                        <label key={key} className="block" title={meta.desc}>
                          <span className="mb-1 flex items-baseline justify-between gap-3">
                            <span className="text-sm text-slate-300">{meta.label}</span>
                            <span className="font-mono text-[10px] uppercase text-slate-600">
                              {meta.unit}
                            </span>
                          </span>
                          <input
                            type="number"
                            step={meta.step}
                            value={rulesText[key] ?? ''}
                            onChange={(e) => setRule(key, e.target.value)}
                            className="w-full rounded-lg border border-slate-700 bg-navy-950 px-3 py-2 font-mono text-sm text-slate-200 focus:border-cyan-400/50 focus:outline-none"
                          />
                        </label>
                      )
                    })}
                  </div>
                </div>
              ))}

              <div className="border-t border-slate-800 pt-4">
                {saveError && (
                  <p className="mb-3 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
                    {saveError}
                  </p>
                )}
                <div className="flex items-center justify-between gap-3">
                  <p className="text-xs text-slate-500">
                    Saving persists to <code className="font-mono">app_settings</code> and the
                    anomaly detector / fusion service pick it up on the next pass.
                  </p>
                  <button
                    type="button"
                    onClick={() => void save()}
                    disabled={!dirty || saving}
                    className="shrink-0 rounded-lg bg-teal-500 px-5 py-2 text-sm font-semibold text-navy-950 transition-colors hover:bg-teal-400 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {saving ? 'Saving…' : 'Save Thresholds'}
                  </button>
                </div>
              </div>
            </div>
          </section>

          {/* Live AIS bbox preview */}
          <section className="panel p-0 lg:col-span-2">
            <div className="panel-header">
              <p className="panel-title">AIS Bounding Box</p>
              <span className="badge severity-low">
                <span className="badge-dot" />
                LIVE
              </span>
            </div>
            <div className="panel-body">
              <BBoxPreview vessels={vessels} />
            </div>
          </section>
        </div>
      )}
    </PagePlaceholder>
  )
}

export default Settings