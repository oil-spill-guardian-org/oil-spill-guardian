import PagePlaceholder from '../components/PagePlaceholder'

const VESSEL_ROWS = [
  {
    mmsi: '636019412',
    name: 'MT Oceanus',
    type: 'Tanker',
    flag: 'LR',
    course: '241°',
    speed: '12.4 kn',
    status: 'Underway',
    tone: 'text-teal-500',
  },
  {
    mmsi: '667001203',
    name: 'MFV Delta Star',
    type: 'Fishing',
    flag: 'SL',
    course: '087°',
    speed: '6.1 kn',
    status: 'Underway',
    tone: 'text-slate-400',
  },
  {
    mmsi: '224912340',
    name: 'MT Aegean Spirit',
    type: 'Tanker',
    flag: 'ES',
    course: '312°',
    speed: '14.8 kn',
    status: 'Underway',
    tone: 'text-slate-400',
  },
  {
    mmsi: '636018844',
    name: 'MV Calabar Bridge',
    type: 'Cargo',
    flag: 'LR',
    course: '178°',
    speed: '11.0 kn',
    status: 'Underway',
    tone: 'text-slate-400',
  },
  {
    mmsi: '667001545',
    name: 'FV Sierra Dawn',
    type: 'Fishing',
    flag: 'SL',
    course: '—',
    speed: '0.0 kn',
    status: 'Moored',
    tone: 'text-slate-400',
  },
] as const

function Ships() {
  return (
    <PagePlaceholder
      sectionCode="SYS-04 / SHIPS"
      title="Vessel Traffic"
      description="AIS-derived fleet table — position, course, speed, and alert state for every tracked vessel in the Gulf of Guinea."
      owner="Task 6.6 · AIS Vessels"
      status="in-progress"
    >
      {/* Fleet summary */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="kpi-card">
          <p className="kpi-label">Tracked</p>
          <p className="kpi-value text-teal-500">1,284</p>
          <p className="kpi-delta text-teal-500">▲ 12.4% vs 24h</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Underway</p>
          <p className="kpi-value">1,041</p>
          <p className="kpi-delta text-slate-500">81.1%</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">Anchored / Moored</p>
          <p className="kpi-value">198</p>
          <p className="kpi-delta text-slate-500">15.4%</p>
        </div>
        <div className="kpi-card">
          <p className="kpi-label">AIS Gaps</p>
          <p className="kpi-value text-amber-400">23</p>
          <p className="kpi-delta text-amber-400">● 5 stale &gt; 6h</p>
        </div>
      </div>

      {/* Fleet table */}
      <section className="panel mt-6 overflow-hidden p-0">
        <div className="panel-header">
          <p className="panel-title">Active Fleet</p>
          <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">
            AIS · 5 sampled
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-500">
                <th className="px-5 py-3 font-medium">MMSI</th>
                <th className="px-5 py-3 font-medium">Name</th>
                <th className="px-5 py-3 font-medium">Type</th>
                <th className="px-5 py-3 font-medium">Flag</th>
                <th className="px-5 py-3 font-medium">Course</th>
                <th className="px-5 py-3 font-medium">Speed</th>
                <th className="px-5 py-3 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {VESSEL_ROWS.map((vessel) => (
                <tr key={vessel.mmsi} className="text-slate-300 hover:bg-slate-800/30">
                  <td className="px-5 py-3 font-mono text-xs text-slate-400">{vessel.mmsi}</td>
                  <td className="px-5 py-3 font-medium text-slate-100">{vessel.name}</td>
                  <td className="px-5 py-3 text-slate-300">{vessel.type}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-500">{vessel.flag}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-400">{vessel.course}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-400">{vessel.speed}</td>
                  <td className="px-5 py-3">
                    <span className="inline-flex items-center gap-1.5 text-xs font-medium">
                      <span className={`h-1.5 w-1.5 rounded-full bg-current ${vessel.tone}`} />
                      <span className={vessel.tone}>{vessel.status}</span>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </PagePlaceholder>
  )
}

export default Ships
