import type { VesselOut } from '../api/types'

/**
 * ShipTable — a reusable, live vessel table (Task 9.x demo component).
 *
 * Renders the tracked fleet straight from the app store (hydrated from
 * GET /api/vessels and kept fresh by WebSocket `position` pushes), showing
 * MMSI, name, type, course, speed and a derived operational status. Used by the
 * Dashboard so "vessels tracked" is more than a number.
 */

const SHIP_TYPE_LABEL: Record<number, string> = {
  70: 'Cargo',
  71: 'Cargo',
  72: 'Cargo',
  80: 'Tanker',
  81: 'Tanker',
  82: 'Tanker',
  83: 'Tanker',
  84: 'Tanker',
  30: 'Fishing',
  31: 'Fishing',
  32: 'Fishing',
}

function shipTypeLabel(shipType: number | null): string {
  if (shipType == null) return '—'
  return SHIP_TYPE_LABEL[shipType] ?? `Type ${shipType}`
}

/** Derive a simple Underway / Moored state from the latest speed fix. */
function statusFor(speed: number | null): { label: string; tone: string } {
  if (speed == null) return { label: 'No fix', tone: 'text-slate-500' }
  if (speed < 0.5) return { label: 'Moored / Stopped', tone: 'text-amber-400' }
  return { label: 'Underway', tone: 'text-teal-500' }
}

function formatNumeric(value: number | null, suffix = ''): string {
  if (value == null) return '—'
  return `${value.toFixed(1)}${suffix}`
}

interface ShipTableProps {
  vessels: VesselOut[]
  /** Cap how many rows render (dashboard panel keeps it compact). */
  limit?: number
}

function ShipTable({ vessels, limit }: ShipTableProps) {
  const rows = typeof limit === 'number' ? vessels.slice(0, limit) : vessels

  if (rows.length === 0) {
    return (
      <p className="px-5 py-10 text-center text-xs text-slate-500">
        No vessels tracked yet — waiting for the live AIS feed…
      </p>
    )
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-500">
            <th className="px-5 py-3 font-medium">MMSI</th>
            <th className="px-5 py-3 font-medium">Name</th>
            <th className="px-5 py-3 font-medium">Type</th>
            <th className="px-5 py-3 font-medium">Course</th>
            <th className="px-5 py-3 font-medium">Speed</th>
            <th className="px-5 py-3 font-medium">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800">
          {rows.map((vessel) => {
            const status = statusFor(vessel.speed)
            return (
              <tr
                key={vessel.mmsi}
                className="text-slate-300 hover:bg-slate-800/30"
              >
                <td className="px-5 py-3 font-mono text-xs text-slate-400">
                  {vessel.mmsi}
                </td>
                <td className="px-5 py-3 font-medium text-slate-100">
                  {vessel.name ?? '—'}
                </td>
                <td className="px-5 py-3 text-slate-300">
                  {shipTypeLabel(vessel.ship_type)}
                </td>
                <td className="px-5 py-3 font-mono text-xs text-slate-400">
                  {vessel.course != null ? `${Math.round(vessel.course)}°` : '—'}
                </td>
                <td className="px-5 py-3 font-mono text-xs text-slate-400">
                  {formatNumeric(vessel.speed, ' kn')}
                </td>
                <td className="px-5 py-3">
                  <span
                    className={`inline-flex items-center gap-1.5 text-xs font-medium ${status.tone}`}
                  >
                    <span className="h-1.5 w-1.5 rounded-full bg-current" />
                    {status.label}
                  </span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export default ShipTable
