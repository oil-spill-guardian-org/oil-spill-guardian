import React from 'react'

interface EmptyStateProps {
  title: string
  description: string
  CTA?: string
  onCTA?: () => void
  icon?: React.ReactNode
  className?: string
}

function EmptyState({
  title,
  description,
  CTA,
  onCTA,
  icon: Icon,
  className,
}: EmptyStateProps) {
  return (
    <div className={`text-center py-20 ${className}`}>
      {Icon || (
        <div className="mx-auto h-12 w-12 text-slate-600 mb-4">
          <svg
            className="h-12 w-12"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth={1.5}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M12 4.5 L21 19.5 L3 19.5 Z" />
            <path d="M12 9.5 L12 14" />
            <circle cx="12" cy="16.4" r="0.9" fill="currentColor" stroke="none" />
          </svg>
        </div>
      )}
      <h3 className="text-xl font-medium text-slate-100 mb-2">{title}</h3>
      <p className="text-slate-400 mb-6">{description}</p>
      {CTA && (
        <div className="flex gap-3 justify-center">
          {onCTA && (
            <button
              onClick={onCTA}
              className="rounded-lg border border-cyan-400/40 bg-cyan-400/10 px-4 py-2 text-sm font-medium text-cyan-400 transition-colors hover:bg-cyan-400/20"
            >
              {CTA}
            </button>
          )}
          {!onCTA && (
            <button
              className="rounded-lg border border-slate-700 bg-slate-800/60 px-4 py-2 text-sm text-slate-300 hover:bg-slate-800/40"
            >
              OK
            </button>
          )}
        </div>
      )}
    </div>
  )
}

export default EmptyState
export { EmptyState }