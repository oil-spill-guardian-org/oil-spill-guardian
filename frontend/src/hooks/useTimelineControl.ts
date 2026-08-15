/**
 * useTimelineControl (Task 6.7) — the presenter's replay transport state.
 *
 * Exposes the play/pause + speed knobs that drive the demo narrative and keeps
 * the backend in sync:
 *
 *   * On mount it hydrates from GET /api/settings so the active speed/paused
 *     state reflects what the backend replay script is actually using.
 *   * `setSpeed(n)` / `setPaused(b)` update local state immediately (so the
 *     Timeline page stops/starts polling right away) and then best-effort
 *     persist to app_settings via PUT /api/settings — the Task 7.1 replay
 *     script reads REPLAY_SPEED / REPLAY_PAUSED live each tick, so the real
 *     cadence follows within ~250ms.
 *
 * Writes are fire-and-forget (`.catch(() => {})`, matching the repo's
 * best-effort convention) so a flaky backend never blocks the demo controls.
 */
import { useCallback, useEffect, useRef, useState } from 'react'

import { api } from '../api/client'
import type { SettingsOut, SettingsUpdate } from '../api/types'

/** Speed presets shown as buttons on the Timeline page. */
export const REPLAY_SPEEDS = [1, 2, 4, 8] as const

/** ms to wait between writes so rapid clicks collapse into one PUT. */
const SAVE_DEBOUNCE_MS = 300

export interface TimelineControl {
  /** Active replay multiplier (1x/2x/4x/8x, or the backend value if unset). */
  speed: number
  /** True while the presenter has paused the feed. */
  paused: boolean
  /** Set the replay multiplier and persist it to app_settings. */
  setSpeed: (speed: number) => void
  /** Toggle play/pause. */
  togglePause: () => void
  /** Explicitly set play/pause. */
  setPaused: (paused: boolean) => void
}

export function useTimelineControl(): TimelineControl {
  const [speed, setSpeedState] = useState<number>(REPLAY_SPEEDS[2])
  const [paused, setPausedState] = useState(false)

  // Debounced writers so burst clicks issue one PUT each.
  const speedTimer = useRef<number | null>(null)
  const pausedTimer = useRef<number | null>(null)

  useEffect(() => {
    let cancelled = false
    api
      .get<SettingsOut>('/settings')
      .then(({ data }) => {
        if (cancelled) return
        if (typeof data.replay_speed === 'number' && data.replay_speed > 0) {
          setSpeedState(data.replay_speed)
        }
        setPausedState(Boolean(data.replay_paused))
      })
      .catch(() => {
        // Backend unreachable (or 401 already redirected) — keep defaults.
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(
    () => () => {
      if (speedTimer.current !== null) window.clearTimeout(speedTimer.current)
      if (pausedTimer.current !== null) window.clearTimeout(pausedTimer.current)
    },
    [],
  )

  const persistSpeed = useCallback((next: number) => {
    if (speedTimer.current !== null) window.clearTimeout(speedTimer.current)
    speedTimer.current = window.setTimeout(() => {
      speedTimer.current = null
      const body: SettingsUpdate = { replay_speed: next }
      api.put('/settings', body).catch(() => {
        // Best-effort — the demo controls must never dead-end on a PUT.
      })
    }, SAVE_DEBOUNCE_MS)
  }, [])

  const persistPaused = useCallback((next: boolean) => {
    if (pausedTimer.current !== null) window.clearTimeout(pausedTimer.current)
    pausedTimer.current = window.setTimeout(() => {
      pausedTimer.current = null
      const body: SettingsUpdate = { replay_paused: next }
      api.put('/settings', body).catch(() => {
        // Best-effort — pause still works locally even if the PUT fails.
      })
    }, SAVE_DEBOUNCE_MS)
  }, [])

  const setSpeed = useCallback(
    (next: number) => {
      setSpeedState(next)
      persistSpeed(next)
    },
    [persistSpeed],
  )

  const setPaused = useCallback(
    (next: boolean) => {
      setPausedState(next)
      persistPaused(next)
    },
    [persistPaused],
  )

  const togglePause = useCallback(() => {
    setPausedState((prev) => {
      const next = !prev
      persistPaused(next)
      return next
    })
  }, [persistPaused])

  return { speed, paused, setSpeed, togglePause, setPaused }
}

export default useTimelineControl