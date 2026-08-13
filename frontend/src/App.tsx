import { BrowserRouter, Routes, Route } from 'react-router-dom'
import { useEffect } from 'react'
import Navbar from './components/Navbar'
import LiveFeedToast from './components/LiveFeedToast'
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
import Login from './pages/Login'
import { useAuth } from './hooks/useAuth'

/**
 * Authentication guard component.
 * 
 * - Redirects to /login when no token and trying to access protected routes
 * - Allows access to /login without token
 * - Permits access to protected routes when authenticated
 */
function AuthGuard({
  children,
}: {
  children: React.ReactNode
}) {
  const { isAuthenticated, loading } = useAuth()

  useEffect(() => {
    const checkAuth = async () => {
      // If loading, wait - the useAuth effect will set state on mount
      if (loading) return
      
      if (!isAuthenticated) {
        // Allow /login path without authentication
        const path = window.location.pathname
        if (path === '/login') {
          return
        }
        // Redirect to login for all other unprotected paths
        window.location.pathname = '/login'
      }
    }

    checkAuth()
  }, [isAuthenticated, loading])

  if (loading) {
    // Show nothing while loading - let useAuth finish its initial check
    return null
  }

  return children
}

function App() {
  // Mount the live feed for the whole app: connects /ws/live?token=<jwt>,
  // auto-reconnects with backoff, and fans events into the app store
  // (Task 6.2). Return value is intentionally unused — health is mirrored into
  // connectionStore, which the Navbar already reads.
  useWebSocket()

  return (
    <BrowserRouter>
      <LiveFeedToast />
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
          <Route path="/login" element={<Login />} />
          {/* Protected routes - require authentication */}
          <Route
            path="/"
            element={
              <AuthGuard>
                <Dashboard />
              </AuthGuard>
            }
          />
          <Route
            path="/map"
            element={
              <AuthGuard>
                <MapView />
              </AuthGuard>
            }
          />
          <Route
            path="/alerts"
            element={
              <AuthGuard>
                <Alerts />
              </AuthGuard>
            }
          />
          <Route
            path="/ships"
            element={
              <AuthGuard>
                <Ships />
              </AuthGuard>
            }
          />
          <Route
            path="/stats"
            element={
              <AuthGuard>
                <Stats />
              </AuthGuard>
            }
          />
          <Route
            path="/timeline"
            element={
              <AuthGuard>
                <Timeline />
              </AuthGuard>
            }
          />
          <Route
            path="/settings"
            element={
              <AuthGuard>
                <Settings />
              </AuthGuard>
            }
          />
        </Routes>
        <footer className="border-t border-slate-800 px-6 py-4">
          <p className="mx-auto max-w-[1600px] text-xs text-slate-600">
            Oil Spill Guardian · Command & Control · Gulf of Guinea ·{' '}
            <span className="font-mono">v0.1.0</span>
          </p>
        </footer>
      </div>
    </BrowserRouter>
  )
}

export default App
