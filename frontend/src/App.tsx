import { BrowserRouter, Routes, Route } from 'react-router-dom'
import Navbar from './components/Navbar'
import Dashboard from './pages/Dashboard'
import MapView from './pages/MapView'
import Alerts from './pages/Alerts'
import Ships from './pages/Ships'
import Stats from './pages/Stats'
import Timeline from './pages/Timeline'
import Settings from './pages/Settings'
import SceneCache from './pages/SceneCache'
import Styleguide from './pages/Styleguide'

function App() {
  return (
    <BrowserRouter>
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
