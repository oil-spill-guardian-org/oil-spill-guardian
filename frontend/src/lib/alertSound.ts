/**
 * Alert chime (Task 9.2 / feeds Task 6.4 toast).
 *
 * Plays the subtle 2-beep 880 Hz `alert.wav`. Volume is kept low (0.35)
 * because this fires on *every* alert. Reuses a single Audio element so
 * rapid successive alerts restart cleanly instead of stacking.
 *
 * Usage (e.g. inside a toast shown on an `alert` WebSocket event):
 *   import { playAlertSound } from '../lib/alertSound'
 *   playAlertSound()
 */
import alertUrl from '../assets/sounds/alert.wav'

export interface AlertSoundOptions {
  /** 0..1 output volume (default 0.35 — intentionally subtle). */
  volume?: number
}

/** Public URL of the bundled alert sound (useful for tests/tools). */
export { alertUrl }

let audio: HTMLAudioElement | null = null

function getAudio(volume: number): HTMLAudioElement | null {
  if (typeof window === 'undefined' || typeof Audio === 'undefined') return null
  if (!audio) {
    audio = new Audio(alertUrl)
    audio.preload = 'auto'
  }
  audio.volume = volume
  return audio
}

/** Play the alert chime. Safe to call once per toast / on every alert. */
export function playAlertSound(options: AlertSoundOptions = {}): void {
  const el = getAudio(options.volume ?? 0.35)
  if (!el) return
  try {
    el.currentTime = 0
    // Browsers may block autoplay until a first user gesture — swallow it.
    void el.play().catch(() => {})
  } catch {
    /* ignore */
  }
}