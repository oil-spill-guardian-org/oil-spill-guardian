import type { ReactNode } from 'react'

interface PagePlaceholderProps {
  sectionCode: string
  title: string
  description: string
  owner: string
  status: 'planned' | 'in-progress'
  children: ReactNode
}

/**
 * Shared shell for Task 6.1 placeholder pages.
 *
 * Each page gets the same command-and-control anatomy:
 *   - mono section code + KPI strip (number-forward, JetBrains Mono)
 *   - title / description panel
 *   - the page-specific placeholder content
 *   - owner attribution so Task 6.x owners can claim the slot
 */
function PagePlaceholder({
  sectionCode,
  title,
  description,
  owner,
  status,
  children,
}: PagePlaceholderProps) {
  return (
    <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-8 sm:px-6">
      {/* Page header — mono section code + status */}
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="font-mono text-xs uppercase tracking-widest text-teal-500">
            {sectionCode}
          </p>
          <h1 className="mt-1 text-2xl font-semibold text-slate-100">{title}</h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
            {description}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`badge ${
              status === 'in-progress'
                ? 'severity-med'
                : 'border-slate-700 bg-slate-800/60 text-slate-300'
            }`}
          >
            <span className="badge-dot" />
            {status === 'in-progress' ? 'In Progress' : 'Planned'}
          </span>
          <span className="badge border-slate-700 bg-slate-800/60 text-slate-300">
            {owner}
          </span>
        </div>
      </div>

      {children}
    </main>
  )
}

export default PagePlaceholder
