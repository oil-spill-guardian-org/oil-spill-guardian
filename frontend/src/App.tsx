import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { useEffect, useState } from 'react'
import axios from 'axios'
import Navbar from './components/Navbar'
import { useWebSocket } from './hooks/useWebSocket'
import Dashboard from './pages/Dashboard'
import MapView from './pages/MapView'
import Alerts from './pages/Alerts'
import Ships from './pages/Ships'
import Stats from './pages/Stats'
import Timeline from './pages/Timeline'
import Settings from './pages/Settings'
import SceneCache from './pages/SceneCache'
import Styleguide from './pages/Styleguide'

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

type AlertRow = {
  id: number
  type: string
  severity: string
  title: string
  message: string | null
  status: string
  created_at: string | null
}

function AlertsToast() {
  const [alerts, setAlerts] = useState<AlertRow[]>([])

  useEffect(() => {
    let cancelled = false
    const poll = async () => {
      try {
        const { data } = await axios.get(`${API_BASE}/api/alerts/open`, { timeout: 5000 })
        if (!cancelled) {
          const rows = Array.isArray(data) ? data : []
          setAlerts(rows)
        }
      } catch {
        // ignore polling errors when backend is not ready
      }
    }
    poll()
    const id = setInterval(poll, 2000)
    return () => {
      cancelled = true
      clearInterval(id)
    }
  }, [])

  if (!alerts.length) return null

  return (
    <div className="fixed right-4 top-4 z-50 w-80 space-y-2">
      {alerts.map((a) => (
        <div
          key={a.id}
          className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-left text-amber-200 shadow-lg"
        >
          <p className="text-xs font-semibold uppercase tracking-wide">{a.severity}  ·  {a.type}</p>
          <p className="mt-1 text-sm font-medium text-amber-100">{a.title}</p>
          {a.message ? <p className="mt-1 text-xs text-amber-200/80">{a.message}</p> : null}
          <p className="mt-2 text-[10px] text-amber-300/70">
            {a.created_at ? new Date(a.created_at).toLocaleTimeString() : ''}
          </p>
        </div>
      ))}
    </div>
  )
}

function App() {
  // Mount the live feed for the whole app: connects /ws/live?token=<jwt>,
  // auto-reconnects with backoff, and fans events into the app store
  // (Task 6.2). Return value is intentionally unused — health is mirrored into
  // connectionStore, which the Navbar already reads.
  useWebSocket()

  return (
    <BrowserRouter>
      <AlertsToast />
      <div className="flex min-h-screen flex-col bg-navy-950 text-slate-300">
        <Navbar />
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/map" element={<MapView />} />
          <Route path="/alerts" element={<Alerts />} />
          <Route path="/ships" element={<Ships />} />
          <Route path="/stats" element={<Stats />} />
          <Route path="/timeline" element={<Timeline />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/scenes" element={<SceneCache />} />
          <Route path="/styleguide" element={<Styleguide />} />
        </Routes>
        <footer className="border-t border-slate-800 px-6 py-4">
          <p className="mx-auto max-w-[1600px] text-xs text-slate-600">
            Oil Spill Guardian · Command &amp; Control · Gulf of Guinea ·{' '}
            <span className="font-mono">v0.1.0</span>
          </p>
        </footer>
      </div>
    </BrowserRouter>
  )
}

export default App
