/**
 * useVessels (Task 6.2) — read hook over the app store's vessel snapshot.
 *
 * Selects `vessels` from `useAppStore` so every tracked vessel re-renders when
 * the REST snapshot loads or a live `position` push updates its latest fix.
 * When `hydrate` is true (default) it pulls the initial fleet from
 * GET /api/vessels on mount.
 */
import { useEffect } from 'react'

import { api } from '../api/client'
import type { VesselOut } from '../api/types'
import { useAppStore } from '../store/useAppStore'

export function useVessels(hydrate = true): VesselOut[] {
  const vessels = useAppStore((state) => state.vessels)
  const setVessels = useAppStore((state) => state.setVessels)

  useEffect(() => {
    if (!hydrate) return

    let cancelled = false
    api
      .get<VesselOut[]>('/vessels')
      .then(({ data }) => {
        if (!cancelled) setVessels(Array.isArray(data) ? data : [])
      })
      .catch(() => {
        // Backend not ready yet, or a 401 already redirected — stay on the
        // current state and let the live feed fill the gap.
      })

    return () => {
      cancelled = true
    }
  }, [hydrate, setVessels])

  return vessels
}

export type { VesselOut }
