/**
 * Ships registry (Task 6.6) — real fleet table from GET /api/vessels.
 *
 * The backend denormalises each vessel's latest fix, so this page renders the
 * live AIS picture: MMSI, name, type, flag, last position and a derived
 * operational status. The table is hydrated once from the REST endpoint and
 * kept fresh by the WebSocket `position` pushes that land in the app store
 * (the store is written here too, so Dashboard/Map share the same snapshot).
 *
 * The backend schema has no `flag` field, so it is derived deterministically
 * from the vessel's MMSI MID (digits 3–5) — the standard AIS registry code.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import PagePlaceholder from '../components/PagePlaceholder'
import EmptyState from '../components/EmptyState'
import ErrorToast from '../components/ErrorToast'
import { api } from '../api/client'
import type { VesselOut } from '../api/types'
import { useAppStore } from '../store/useAppStore'

/** MMSI Maritime Identification Digit (chars 3–5) -> ISO-3166 alpha-2 flag. */
const MID_TO_FLAG: Record<string, string> = {
  201: 'DK', 202: 'DK', 203: 'DK', 204: 'DK', 205: 'DK', 206: 'DK', 207: 'DK',
  209: 'DK', 211: 'DE', 218: 'DE', 219: 'DK',
  224: 'ES', 225: 'ES', 226: 'FR', 227: 'FR', 228: 'FR', 229: 'MT',
  230: 'FI', 231: 'FO', 232: 'GB', 233: 'GB', 234: 'GB', 235: 'GB', 236: 'GI',
  238: 'HR', 240: 'GR', 241: 'GR', 244: 'NL', 245: 'NL', 246: 'NL', 247: 'IT',
  249: 'MT', 250: 'IE', 251: 'IS', 253: 'LU', 255: 'PT', 256: 'MT', 257: 'NO',
  258: 'NO', 259: 'NO', 261: 'PL', 265: 'SE', 266: 'SE', 267: 'SK', 268: 'SM',
  269: 'CH', 271: 'TR', 273: 'RU', 274: 'RO', 275: 'LV', 276: 'EE', 277: 'LT',
  278: 'SI', 279: 'RS', 308: 'BS', 309: 'BS', 310: 'BM', 311: 'BS', 312: 'BZ',
  314: 'BB', 316: 'CA', 319: 'KY', 327: 'VG', 329: 'GP', 330: 'GP', 338: 'US',
  366: 'US', 367: 'US', 368: 'US', 369: 'US', 341: 'VC', 343: 'VC', 345: 'MX',
  350: 'PA', 351: 'PA', 352: 'PA', 353: 'PA', 354: 'PA', 355: 'PA', 356: 'PA',
  357: 'PA', 370: 'PA', 371: 'PA', 372: 'PA', 373: 'PA', 374: 'PA', 375: 'PA',
  377: 'VC', 378: 'VG', 379: 'VI', 401: 'AF', 403: 'SA', 408: 'BH', 410: 'BT',
  412: 'CN', 413: 'CN', 414: 'CN', 416: 'TW', 417: 'LK', 419: 'IN', 422: 'IR',
  423: 'AZ', 425: 'IQ', 428: 'IL', 431: 'JP', 432: 'JP', 440: 'KR', 441: 'KR',
  447: 'KW', 450: 'LB', 451: 'KG', 453: 'MO', 455: 'MV', 457: 'MN', 459: 'NP',
  461: 'OM', 463: 'PK', 466: 'QA', 468: 'TM', 470: 'AE', 471: 'AE', 472: 'TJ',
  473: 'YE', 475: 'YE', 477: 'HK', 478: 'HK', 501: 'AU', 503: 'AU', 506: 'MM',
  508: 'BN', 510: 'FM', 511: 'PW', 512: 'NZ', 514: 'KH', 515: 'KH', 516: 'CX',
  518: 'NZ', 520: 'ID', 525: 'ID', 529: 'ID', 531: 'LA', 533: 'MY', 536: 'GU',
  538: 'MH', 540: 'NC', 542: 'NU', 544: 'NR', 546: 'PF', 548: 'PH', 553: 'PG',
  555: 'PN', 557: 'SB', 559: 'AS', 561: 'WS', 563: 'SG', 564: 'SG', 565: 'SG',
  566: 'SG', 567: 'TH', 572: 'TV', 574: 'VN', 576: 'VU', 577: 'VU', 578: 'WF',
  601: 'ZA', 603: 'AO', 605: 'DZ', 607: 'TF', 608: 'AC', 609: 'BI', 610: 'BJ',
  611: 'BW', 612: 'CD', 613: 'CM', 615: 'CG', 616: 'KM', 617: 'CV', 618: 'TF',
  619: 'CI', 620: 'KM', 621: 'DJ', 622: 'EG', 624: 'ER', 625: 'ET', 626: 'GA',
  627: 'GH', 629: 'GM', 630: 'GW', 631: 'GQ', 632: 'GN', 633: 'BF', 634: 'KE',
  635: 'KI', 636: 'LR', 637: 'LR', 642: 'LY', 644: 'LS', 645: 'MU', 647: 'MG',
  649: 'ML', 650: 'MZ', 654: 'MR', 655: 'MS', 656: 'MR', 657: 'NG', 659: 'NA',
  660: 'NU', 661: 'NE', 662: 'VI', 663: 'NO', 664: 'LR', 665: 'PS', 666: 'SO',
  667: 'SL', 668: 'ST', 669: 'SZ', 670: 'TD', 671: 'TG', 672: 'TN', 674: 'TZ',
  675: 'UG', 676: 'CD', 677: 'TZ', 678: 'ZM', 679: 'ZW', 701: 'AR', 710: 'BR',
  720: 'BO', 725: 'CL', 730: 'CO', 735: 'EC', 740: 'FK', 745: 'GF', 750: 'GY',
  755: 'BR', 760: 'PE', 770: 'UY', 775: 'VE', 777: 'VE',
}

function flagFor(mmsi: number): string {
  // MMSI = MID (first 3 digits) + 6 digits for a ship station.
  const mid = String(mmsi).padStart(9, '0').slice(0, 3)
  return MID_TO_FLAG[mid] ?? '—'
}

const SHIP_TYPE_LABEL: Record<number, string> = {
  30: 'Fishing', 31: 'Fishing', 32: 'Fishing', 33: 'Fishing', 34: 'Fishing',
  35: 'Fishing', 36: 'Fishing', 37: 'Fishing',
  60: 'Passenger', 61: 'Passenger',
  70: 'Cargo', 71: 'Cargo', 72: 'Cargo', 73: 'Cargo', 74: 'Cargo', 75: 'Cargo',
  76: 'Cargo', 77: 'Cargo', 79: 'Cargo',
  80: 'Tanker', 81: 'Tanker', 82: 'Tanker', 83: 'Tanker', 84: 'Tanker', 85: 'Tanker',
  87: 'Tanker', 88: 'Tanker', 89: 'Tanker',
  90: 'Other', 91: 'Other', 92: 'Other', 93: 'Other', 94: 'Other', 99: 'Other',
}

function typeLabel(shipType: number | null): string {
  if (shipType == null) return '—'
  return SHIP_TYPE_LABEL[shipType] ?? `Type ${shipType}`
}

function statusFor(speed: number | null): { label: string; tone: string } {
  if (speed == null) return { label: 'No fix', tone: 'text-slate-500' }
  if (speed < 0.5) return { label: 'Moored / Stopped', tone: 'text-amber-400' }
  return { label: 'Underway', tone: 'text-teal-500' }
}

function formatCoord(value: number | null): string {
  if (value == null) return '—'
  return value.toFixed(3)
}

type SortKey = 'mmsi' | 'name' | 'type' | 'flag' | 'position' | 'status'
type SortDir = 'asc' | 'desc'

const COLUMNS: { key: SortKey; label: string }[] = [
  { key: 'mmsi', label: 'MMSI' },
  { key: 'name', label: 'Name' },
  { key: 'type', label: 'Type' },
  { key: 'flag', label: 'Flag' },
  { key: 'position', label: 'Last Position' },
  { key: 'status', label: 'Status' },
]

const EMPTY_STRING = '—'

function sortValue(
  vessel: VesselOut,
  key: SortKey,
): number | string {
  switch (key) {
    case 'mmsi':
      return vessel.mmsi
    case 'name':
      return vessel.name ?? EMPTY_STRING
    case 'type':
      return typeLabel(vessel.ship_type)
    case 'flag':
      return flagFor(vessel.mmsi)
    case 'position':
      return vessel.lon ?? -999
    case 'status':
      return statusFor(vessel.speed).label
  }
}

function Ships() {
  const vessels = useAppStore((state) => state.vessels)
  const setVessels = useAppStore((state) => state.setVessels)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [sortKey, setSortKey] = useState<SortKey>('mmsi')
  const [sortDir, setSortDir] = useState<SortDir>('asc')

  const load = useCallback(async () => {
    setLoading(true)
    setError(false)
    try {
      const { data } = await api.get<VesselOut[]>('/vessels')
      setVessels(Array.isArray(data) ? data : [])
    } catch {
      setError(true)
    } finally {
      setLoading(false)
    }
  }, [setVessels])

  useEffect(() => {
    void load()
  }, [load])

  const toggleSort = (key: SortKey) => {
    if (key === sortKey) {
      setSortDir((dir) => (dir === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortKey(key)
      setSortDir('asc')
    }
  }

  const sorted = useMemo(() => {
    const rows = [...vessels]
    rows.sort((a, b) => {
      const av = sortValue(a, sortKey)
      const bv = sortValue(b, sortKey)
      if (typeof av === 'number' && typeof bv === 'number') {
        return sortDir === 'asc' ? av - bv : bv - av
      }
      const as = String(av).toLowerCase()
      const bs = String(bv).toLowerCase()
      const cmp = as < bs ? -1 : as > bs ? 1 : 0
      return sortDir === 'asc' ? cmp : -cmp
    })
    return rows
  }, [vessels, sortKey, sortDir])

  const underway = vessels.filter((v) => (v.speed ?? 0) >= 0.5).length
  const moored = vessels.filter((v) => v.speed != null && v.speed < 0.5).length
  const gaps = vessels.filter((v) => {
    if (!v.last_seen_at) return true
    const t = new Date(v.last_seen_at).getTime()
    if (Number.isNaN(t)) return true
    return Date.now() - t > 6 * 60 * 60 * 1000
  }).length

  const KPIS = [
    { label: 'Tracked', value: vessels.length.toLocaleString(), delta: 'live AIS feed', tone: 'text-teal-500' },
    { label: 'Underway', value: underway.toLocaleString(), delta: 'sog ≥ 0.5 kn', tone: 'text-teal-500' },
    { label: 'Moored / Stopped', value: moored.toLocaleString(), delta: 'sog < 0.5 kn', tone: 'text-amber-400' },
    { label: 'AIS Gaps', value: gaps.toLocaleString(), delta: 'stale > 6h / no fix', tone: 'text-red-500' },
  ] as const

  return (
    <PagePlaceholder
      sectionCode="SYS-04 / SHIPS"
      title="Vessel Traffic"
      description="AIS-derived fleet table — position, course, speed, and alert state for every tracked vessel in the Gulf of Guinea."
      owner="Task 6.6 · AIS Vessels"
      status="in-progress"
    >
      <ErrorToast />

      {/* Fleet summary — numbers match the live backend feed */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {KPIS.map((kpi) => (
          <div key={kpi.label} className="kpi-card">
            <p className="kpi-label">{kpi.label}</p>
            <p className={`kpi-value ${kpi.tone}`}>{kpi.value}</p>
            <p className={`kpi-delta ${kpi.tone}`}>{kpi.delta}</p>
          </div>
        ))}
      </div>

      {/* Fleet table */}
      <section className="panel mt-6 overflow-hidden p-0">
        <div className="panel-header">
          <p className="panel-title">Active Fleet</p>
          <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">
            AIS · {loading ? '…' : vessels.length} live
          </span>
        </div>

        {error && vessels.length === 0 ? (
          <div className="px-5 py-14 text-center">
            <p className="text-sm text-red-400">Could not reach the vessels API.</p>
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
          </div>
        ) : loading ? (
          <div className="divide-y divide-slate-800">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="grid grid-cols-2 gap-4 px-5 py-4 sm:grid-cols-6">
                {Array.from({ length: 6 }).map((__, j) => (
                  <div key={j} className="skeleton h-3 rounded" />
                ))}
              </div>
            ))}
          </div>
        ) : vessels.length === 0 ? (
          <EmptyState
            title="No vessels tracked yet"
            description="Waiting for the live AIS feed — new positions appear here automatically as they arrive."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-500">
                  {COLUMNS.map((col) => (
                    <th key={col.key} className="px-5 py-3 font-medium">
                      <button
                        type="button"
                        onClick={() => toggleSort(col.key)}
                        className="inline-flex items-center gap-1 uppercase tracking-wider transition-colors hover:text-slate-300"
                      >
                        {col.label}
                        <span className="text-[10px] text-cyan-400">
                          {sortKey === col.key ? (sortDir === 'asc' ? '▲' : '▼') : ''}
                        </span>
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {sorted.map((vessel) => {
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
                        {typeLabel(vessel.ship_type)}
                      </td>
                      <td className="px-5 py-3 font-mono text-xs text-slate-500">
                        {flagFor(vessel.mmsi)}
                      </td>
                      <td className="px-5 py-3 font-mono text-xs text-slate-400">
                        {vessel.lat != null && vessel.lon != null
                          ? `${formatCoord(vessel.lat)}, ${formatCoord(vessel.lon)}`
                          : '—'}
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
        )}
      </section>
    </PagePlaceholder>
  )
}

export default Ships
