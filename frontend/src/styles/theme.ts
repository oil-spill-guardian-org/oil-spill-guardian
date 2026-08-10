/**
 * Oil Spill Guardian — Design Tokens (single source of truth)
 *
 * This object is the ONLY place hex values are defined. Tailwind config,
 * Leaflet markers/overlays, and Chart.js all import from here so the
 * palette can never drift between layers.
 *
 * Locked palette (Task 6.0):
 *   Base:     deep navy  — slate-950 #020617 / slate-900 #0f172a
 *   Warnings: amber-400  — #fbbf24
 *   Critical: red-500    — #ef4444
 *   SAR/overlay/status:  teal-500 #14b8a6 / cyan-400 #22d3ee
 */
export const palette = {
  /** Base — deep navy backgrounds */
  navy: {
    950: '#020617',
    900: '#0f172a',
    800: '#1e293b',
    700: '#334155',
    600: '#475569',
    500: '#64748b',
    400: '#94a3b8',
    300: '#cbd5e1',
    200: '#e2e8f0',
    100: '#f1f5f9',
    50: '#f8fafc',
  },

  /** Warnings — amber */
  amber: {
    400: '#fbbf24',
    500: '#f59e0b',
    600: '#d97706',
  },

  /** Critical — red */
  red: {
    500: '#ef4444',
    600: '#dc2626',
    700: '#b91c1c',
  },

  /** SAR / overlay / status — teal + cyan */
  teal: {
    500: '#14b8a6',
    600: '#0d9488',
    700: '#0f766e',
  },
  cyan: {
    400: '#22d3ee',
    500: '#06b6d4',
    600: '#0891b2',
  },

  /** Semantic severity tokens — used everywhere (badges, KPIs, map overlays) */
  severity: {
    low: '#14b8a6', // teal-500 — monitored / normal
    med: '#fbbf24', // amber-400 — watch / warning
    high: '#ef4444', // red-500 — critical / action required
  },

  /** Chart.js friendly aliases (same hex values, semantic names) */
  chart: {
    grid: '#1e293b',
    tick: '#94a3b8',
    tooltipBg: '#0f172a',
    tooltipBorder: '#334155',
  },
} as const

export type Palette = typeof palette

/** Convenience export for Leaflet/Chart.js consumers */
export const severityColors = palette.severity

export default palette