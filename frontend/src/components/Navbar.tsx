import { NavLink } from 'react-router-dom'
import type { ConnectionStatus } from '../store/connectionStore'
import { useConnectionStore } from '../store/connectionStore'

const NAV_ITEMS = [
  { path: '/', label: 'Dashboard', end: true },
  { path: '/map', label: 'Map', end: false },
  { path: '/alerts', label: 'Alerts', end: false },
  { path: '/ships', label: 'Ships', end: false },
  { path: '/stats', label: 'Stats', end: false },
  { path: '/timeline', label: 'Timeline', end: false },
  { path: '/settings', label: 'Settings', end: false },
] as const

const STATUS_CONFIG: Record<
  ConnectionStatus,
  { dot: string; label: string; text: string }
> = {
  live: { dot: 'bg-emerald-400', label: 'LIVE', text: 'text-emerald-400' },
  replaying: { dot: 'bg-amber-400', label: 'REPLAY', text: 'text-amber-400' },
  offline: { dot: 'bg-red-500', label: 'OFFLINE', text: 'text-red-500' },
}

interface StatusIndicatorProps {
  status: ConnectionStatus
  format: 'navbar' | 'sidebar'
}

function StatusIndicator({ status, format }: StatusIndicatorProps) {
  const config = STATUS_CONFIG[status]

  if (format === 'navbar') {
    return (
      <div className="flex items-center gap-3">
        <span className="hidden items-center gap-1.5 rounded-full border border-slate-700 bg-slate-800/60 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-widest sm:inline-flex">
          <span className="relative flex h-2 w-2">
            {status === 'live' && (
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />
            )}
            <span className={`relative inline-flex h-2 w-2 rounded-full ${config.dot}`} />
          </span>
          <span className={config.text}>{config.label}</span>
        </span>
        <div className="hidden md:block h-6 w-px bg-slate-800" />
        <p className="hidden font-mono text-xs text-slate-500 md:block">
          <span className="text-slate-300">UTC</span> 2026-08-08 19:42
        </p>
      </div>
    )
  }

  return (
    <div className="flex items-center gap-2">
      <span className="relative flex h-2 w-2">
        {status === 'live' && (
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />
        )}
        <span className={`relative inline-flex h-2 w-2 rounded-full ${config.dot}`} />
      </span>
      <span className={`text-xs font-medium ${config.text}`}>{config.label}</span>
    </div>
  )
}

function Navbar() {
  const status = useConnectionStore((state) => state.status)

  return (
    <header className="sticky top-0 z-40 border-b border-slate-800 bg-navy-950/90 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-[1600px] items-center justify-between gap-4 px-4 sm:px-6">
        {/* Brand */}
        <NavLink to="/" className="flex shrink-0 items-center gap-3">
          <div className="grid h-9 w-9 place-content-center rounded-lg border border-teal-500/40 bg-teal-500/10">
            <span className="font-mono text-sm font-bold text-teal-500">OSG</span>
          </div>
          <div className="hidden sm:block">
            <p className="text-sm font-semibold text-slate-100">Oil Spill Guardian</p>
            <p className="text-xs text-slate-500">Command &amp; Control</p>
          </div>
        </NavLink>

        {/* Nav links */}
        <nav className="hidden items-center gap-1 lg:flex" aria-label="Primary">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.path}
              to={item.path}
              end={item.end}
              className={({ isActive }) =>
                `rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                  isActive
                    ? 'bg-slate-800/80 text-slate-100'
                    : 'text-slate-400 hover:bg-slate-800/40 hover:text-slate-200'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>

        {/* Status + mobile toggle */}
        <div className="flex items-center gap-3">
          <StatusIndicator status={status} format="navbar" />
          <button
            type="button"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-800 text-slate-400 lg:hidden"
            aria-label="Toggle navigation"
          >
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          </button>
        </div>
      </div>
    </header>
  )
}

export default Navbar
export { StatusIndicator }
