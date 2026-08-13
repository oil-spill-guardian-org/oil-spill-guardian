import { useEffect, useRef, useState } from 'react'

import { playAlertSound } from '../lib/alertSound'
import { useAppStore } from '../store/useAppStore'
import type { AlertListItem } from '../api/types'

/**
 * LiveFeedToast (Task 9.2 / Task 6.4) — the demo's audible alert cue.
 * Mounted once in the app shell (App.tsx) so it captures live `alert`
 * WebSocket pushes on every screen. Each new alert slides into a bottom-right
 * stack, fires the 2-beep 880 Hz chime (lib/alertSound) and auto-hides after
 * 6s. Capped at MAX_TOASTS (4); the initial REST snapshot is adopted silently.
 */

const MAX_TOASTS = 4
const AUTOHIDE_MS = 6000

/** Local toast = a live alert row plus a stable UI id for its timers. */
interface ToastItem extends AlertListItem {
  toastId: number
}

const SEVERITY_CLASS: Record<string, string> = {
  high: 'severity-high',
  critical: 'severity-high',
  med: 'severity-med',
  medium: 'severity-med',
  low: 'severity-low',
}

const SEVERITY_LABEL: Record<string, string> = {
  high: 'HIGH',
  critical: 'CRIT',
  med: 'MED',
  medium: 'MED',
  low: 'LOW',
}

function LiveFeedToast() {
  const alerts = useAppStore((state) => state.alerts)
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const seen = useRef<Set<number>>(new Set())
  const mounted = useRef(false)

  useEffect(() => {
    // First run: swallow the existing snapshot so only *live* pushes toast.
    if (!mounted.current) {
      for (const alert of alerts) seen.current.add(alert.id)
      mounted.current = true
      return
    }

    const fresh = alerts.filter((alert) => !seen.current.has(alert.id))
    if (fresh.length === 0) return

    // Mark consumed BEFORE scheduling so a re-render can't re-fire mid-timeout.
    fresh.forEach((alert) => seen.current.add(alert.id))
    playAlertSound()

    const next: ToastItem[] = fresh.map((alert) => ({
      ...alert,
      toastId: Date.now() + alert.id,
    }))
    setToasts((prev) => [...next, ...prev].slice(0, MAX_TOASTS))

    fresh.forEach((alert) => {
      const toastId = Date.now() + alert.id
      window.setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.toastId !== toastId))
      }, AUTOHIDE_MS)
    })
  }, [alerts])

  if (toasts.length === 0) return null

  return (
    <div
      aria-live="polite"
      className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-80 max-w-[calc(100vw-2rem)] flex-col gap-3"
    >
      {toasts.map((toast) => {
        const severity = toast.severity ?? 'med'
        const severityClass = SEVERITY_CLASS[severity] ?? 'severity-med'
        const severityLabel =
          SEVERITY_LABEL[severity] ?? severity.toUpperCase()
        const title = toast.title || toast.type || `Alert #${toast.id}`
        return (
          <div
            key={toast.toastId}
            role="status"
            className="osg-toast-in panel pointer-events-auto border-red-500/40 p-4 shadow-panel-hover"
          >
            <div className="flex items-start gap-3">
              <svg
                className="mt-0.5 h-5 w-5 shrink-0 text-red-500"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M12 4.5 L21 19.5 L3 19.5 Z" />
                <path d="M12 9.5 L12 14" />
                <circle cx="12" cy="16.4" r="0.9" fill="currentColor" stroke="none" />
              </svg>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className={`badge ${severityClass}`}>
                    <span className="badge-dot" />
                    {severityLabel}
                  </span>
                  <span className="font-mono text-[10px] text-slate-500">
                    {toast.created_at
                      ? new Date(toast.created_at).toLocaleTimeString([], {
                          hour: '2-digit',
                          minute: '2-digit',
                          second: '2-digit',
                        })
                      : '—'}
                  </span>
                </div>
                <p className="mt-1.5 text-sm font-semibold text-slate-100">
                  {title}
                </p>
                {toast.message ? (
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-400">
                    {toast.message}
                  </p>
                ) : (
                  <p className="mt-0.5 font-mono text-[11px] uppercase tracking-wider text-slate-500">
                    {toast.type}
                    {toast.mmsi != null ? ` · MMSI ${toast.mmsi}` : ''}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() =>
                  setToasts((prev) =>
                    prev.filter((t) => t.toastId !== toast.toastId),
                  )
                }
                className="shrink-0 text-slate-500 transition-colors hover:text-slate-200"
                aria-label="Dismiss alert"
              >
                <svg
                  className="h-4 w-4"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                >
                  <path d="M6 6 L18 18 M18 6 L6 18" />
                </svg>
              </button>
            </div>
          </div>
        )
      })}
    </div>
  )
}

export default LiveFeedToast
