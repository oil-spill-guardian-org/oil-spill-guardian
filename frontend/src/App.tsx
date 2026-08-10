import { BrowserRouter, Routes, Route, Link } from 'react-router-dom'
import Styleguide from './pages/Styleguide'
import SceneCache from './pages/SceneCache'

function Home() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-navy-950 px-6 text-center">
      <div className="grid h-14 w-14 place-content-center rounded-xl border border-teal-500/40 bg-teal-500/10">
        <span className="font-mono text-lg font-bold text-teal-500">OSG</span>
      </div>
      <h1 className="mt-6 text-3xl font-semibold text-slate-100">
        Oil Spill Guardian
      </h1>
      <p className="mt-3 max-w-md text-sm leading-relaxed text-slate-400">
        Maritime oil-spill monitoring, SAR coordination, and alerting.
      </p>
      <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <Link
          to="/scenes"
          className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/50 px-5 py-2.5 text-sm font-medium text-slate-200 transition-colors hover:bg-slate-800"
        >
          Scene Browser
        </Link>
        <Link
          to="/styleguide"
          className="inline-flex items-center gap-2 rounded-lg border border-teal-500/40 bg-teal-500/10 px-5 py-2.5 text-sm font-medium text-teal-500 transition-colors hover:bg-teal-500/20"
        >
          Open Design System
          <span aria-hidden="true">→</span>
        </Link>
      </div>
    </div>
  )
}

function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/scenes" element={<SceneCache />} />
        <Route path="/styleguide" element={<Styleguide />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App