/**
 * Live WebSocket hook (Task 6.2) — connects to `/ws/live?token=<jwt>` on the
 * same origin as the app and fans real-time events into the app store.
 *
 * Design notes (acceptance criteria):
 *  * **Auto-reconnect** — on any close it backs off exponentially (1s → 30s
 *    cap) and reconnects, so a backend restart recovers on its own.
 *  * **No leaked listeners** — all sockets live in ONE module-level singleton
 *    (`liveSocket`). The React hook registers a subscriber through
 *    `useSyncExternalStore`; the store's unsubscribe is invoked on unmount, so
 *    React.StrictMode double-mounts and repeated mounts never stack handlers.
 *  * **Clean teardown** — when the last subscriber leaves, the socket is closed
 *    and every pending reconnect timer is cleared.
 *
 * Events are dispatched into `useAppStore`: `alert` → addAlert,
 * `anomaly` → addAnomaly, `position` → addPosition. Connection health is
 * mirrored into the existing `connectionStore` so the shell's status dot stays
 * truthful.
 */
import { useSyncExternalStore } from 'react'

import { getAuthToken } from '../api/client'
import type {
  WsAlertPayload,
  WsAnomalyPayload,
  WsPositionPayload,
} from '../api/types'
import { useConnectionStore } from '../store/connectionStore'
import { useAppStore } from '../store/useAppStore'

export type WebSocketStatus = 'connecting' | 'open' | 'closed'

/** First reconnect delay in ms — doubled on each failure. */
const RECONNECT_BASE_MS = 1000
/** Maximum reconnect delay in ms. */
const RECONNECT_MAX_MS = 30_000

/**
 * Build the `/ws/live` URL with the auth token in the query string (the
 * backend reads `?token=`; browsers can't set a header on the handshake).
 * Falls back to the build-time VITE_API_BASE_URL when set (e.g. a separate
 * API host during local dev).
 */
function buildSocketUrl(): string | null {
  const token = getAuthToken()
  if (!token) return null

  const base = import.meta.env.VITE_API_BASE_URL as string | undefined
  let url: URL
  if (base) {
    url = new URL('/ws/live', base)
  } else {
    // Served from the same origin as the page (dev proxy or nginx).
    url = new URL('/ws/live', window.location.href)
  }
  if (url.protocol === 'https:') url.protocol = 'wss:'
  else if (url.protocol === 'http:') url.protocol = 'ws:'
  url.searchParams.set('token', token)
  return url.toString()
}

type Subscriber = () => void

class LiveSocket {
  private ws: WebSocket | null = null
  private reconnectTimer: number | null = null
  private retries = 0
  private subscribers = new Set<Subscriber>()
  status: WebSocketStatus = 'closed'

  /** Subscribe to status changes; returns an unsubscribe (always safe to run). */
  subscribe(subscriber: Subscriber): () => void {
    this.subscribers.add(subscriber)
    this.ensureConnected()
    return () => {
      this.subscribers.delete(subscriber)
      // Last subscriber gone → we own the socket, tear it down cleanly.
      if (this.subscribers.size === 0) this.close(true)
    }
  }

  /** React external-store snapshot — the current connection status. */
  getSnapshot(): WebSocketStatus {
    return this.status
  }

  // ------------------------------------------------------------------ connect
  private ensureConnected(): void {
    if (this.status !== 'closed') return
    this.connect()
  }

  private connect(): void {
    const url = buildSocketUrl()
    if (!url) {
      // No token yet (not logged in) — stay closed; a later mount after login
      // will retrigger ensureConnected.
      this.setStatus('closed')
      return
    }

    this.setStatus('connecting')
    const ws = new WebSocket(url)
    this.ws = ws

    ws.onopen = () => {
      // A newer socket may have replaced this one during a reconnect race.
      if (ws !== this.ws) return
      this.retries = 0
      this.setStatus('open')
      useConnectionStore.getState().setStatus('live')
    }

    ws.onmessage = (event: MessageEvent<string>) => {
      if (ws !== this.ws) return
      this.handle(event.data)
    }

    ws.onerror = () => {
      // Error is always followed by onclose — let that drive the reconnect.
      ws.close()
    }

    ws.onclose = () => {
      if (ws !== this.ws) return
      this.ws = null
      this.setStatus('closed')
      useConnectionStore.getState().setStatus('offline')
      this.scheduleReconnect()
    }
  }

  private scheduleReconnect(): void {
    // One timer at a time (guard against overlapping close events) and only
    // while someone still cares about the feed.
    if (this.reconnectTimer !== null || this.subscribers.size === 0) return
    const delay = Math.min(
      RECONNECT_BASE_MS * 2 ** this.retries,
      RECONNECT_MAX_MS,
    )
    this.retries += 1
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null
      this.connect()
    }, delay)
  }

  // ------------------------------------------------------------------- decay
  private close(clearRetries = false): void {
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
    const ws = this.ws
    this.ws = null
    if (ws) {
      // Null handlers first so the close we trigger below does not reschedule
      // a reconnect we no longer own.
      ws.onopen = null
      ws.onmessage = null
      ws.onerror = null
      ws.onclose = null
      try {
        ws.close()
      } catch {
        // already closed / CLOSING — nothing to do
      }
    }
    if (clearRetries) this.retries = 0
    this.setStatus('closed')
  }

  // ------------------------------------------------------------------ messages
  private handle(raw: string): void {
    let message: { event?: string; payload?: unknown } | null = null
    try {
      message = JSON.parse(raw) as { event?: string; payload?: unknown }
    } catch {
      return // non-JSON frame — ignore
    }
    if (!message || typeof message.event !== 'string') return

    const store = useAppStore.getState()
    switch (message.event) {
      case 'alert':
        store.addAlert(message.payload as WsAlertPayload)
        break
      case 'anomaly':
        store.addAnomaly(message.payload as WsAnomalyPayload)
        break
      case 'position':
        store.addPosition(message.payload as WsPositionPayload)
        break
      default:
        // 'connected' / 'ping' carry no store mutation — ignore.
        break
    }
  }

  private setStatus(next: WebSocketStatus): void {
    if (this.status === next) return
    this.status = next
    this.subscribers.forEach((subscriber) => subscriber())
  }
}

/** Single shared connection for the lifetime of the app (until last unsub). */
const liveSocket = new LiveSocket()

/**
 * React hook — returns the current live-feed status and keeps the connection
 * alive while at least one component is subscribed.
 */
export function useWebSocket(): WebSocketStatus {
  return useSyncExternalStore(
    (subscribe) => liveSocket.subscribe(subscribe),
    () => liveSocket.getSnapshot(),
  )
}

