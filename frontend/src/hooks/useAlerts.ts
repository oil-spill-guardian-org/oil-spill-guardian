/**
 * useAlerts (Task 6.2) — read hook over the app store's live alert feed.
 *
 * Selects `alerts` from `useAppStore` so any component that calls this hook
 * re-renders when a WS `alert` push lands or when the REST snapshot changes.
 * When `hydrate` is true (default) it also pulls the initial list from
 * GET /api/alerts on mount so a freshly loaded page is never empty while it
 * waits for the next push.
 */
import { useEffect } from 'react'

import { api } from '../api/client'
import type { AlertListItem } from '../api/types'
import { useAppStore } from '../store/useAppStore'

export function useAlerts(hydrate = true): AlertListItem[] {
  const alerts = useAppStore((state) => state.alerts)
  const setAlerts = useAppStore((state) => state.setAlerts)

  useEffect(() => {
    if (!hydrate) return

    let cancelled = false
    api
      .get<AlertListItem[]>('/alerts')
      .then(({ data }) => {
        if (!cancelled) setAlerts(Array.isArray(data) ? data : [])
      })
      .catch(() => {
        // Backend not ready yet, or a 401 already redirected — stay on the
        // current state and let the live feed fill the gap.
      })

    return () => {
      cancelled = true
    }
  }, [hydrate, setAlerts])

  return alerts
}

export type { AlertListItem }
