import React from 'react'
import { useConnectionStore } from '../store/connectionStore'

interface ErrorToastProps {
  className?: string
  children?: React.ReactNode
}

function ErrorToast({
  className,
  children,
}: ErrorToastProps) {
  const status = useConnectionStore((state) => state.status)

  const isOffline = status === 'offline'

  if (!isOffline) return null

  return (
    <div
      className={`error-toast border-l-4 border-red-500 bg-red-500/10 p-4 rounded-md mb-6 ${className}`}
      role="alert"
      aria-live="polite"
    >
      <div className="flex items-start gap-3">
        <div className="flex-shrink-0">
          <svg
            className="h-5 w-5 text-red-400"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M12 4.5 L15 7.5 L21 7.5" />
            <path d="M12 4.5 L9 7.5 L5 7.5" />
            <path d="M12 7.5L12 12" />
            <path d="M12 12L15 16.5 L21 16.5" />
            <path d="M12 12L9 16.5 L5 16.5" />
          </svg>
        </div>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-medium text-red-400">
            Connection lost — showing cached data
          </p>
          <p className="text-xs text-red-500 mt-1">
            Some features may be limited. Refresh to reconnect.
          </p>
        </div>
      </div>
      {children && <div className="mt-3 text-xs text-red-500">{children}</div>}
    </div>
  )
}

export default ErrorToast
export { ErrorToast }