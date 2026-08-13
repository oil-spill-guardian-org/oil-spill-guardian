/**
 * Typed HTTP client (Task 6.2) — every REST call in the app goes through this
 * single axios instance so auth + error handling live in one place.
 *
 *  * baseURL is the relative `/api` so the same client works against the Vite
 *    dev proxy and the nginx production gateway with zero config changes.
 *  * A JWT is read from localStorage on every request and attached as
 *    `Authorization: Bearer <jwt>`.
 *  * Any 401 response clears the stored token and redirects to `/login` so a
 *    stale/expired session never strands the operator on a dead page.
 */
import axios, {
  AxiosError,
  type AxiosInstance,
  type InternalAxiosRequestConfig,
} from 'axios'

export const API_BASE = '/api'

/** localStorage key holding the operator JWT (written by the login flow). */
export const TOKEN_STORAGE_KEY = 'oil_spill_guardian_token'

/** Login route used as the 401 fallback / landing page. */
export const LOGIN_PATH = '/login'

// ------------------------------------------------------------------ token I/O
export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setAuthToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token)
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY)
    }
  } catch {
    // localStorage can be unavailable (private mode / disabled) — never throw.
  }
}

export function clearAuthToken(): void {
  setAuthToken(null)
}

// ------------------------------------------------------------------ the client
export const api: AxiosInstance = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
})

/** Attach the operator JWT (if any) to every outgoing request. */
api.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = getAuthToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

/**
 * Central 401 handling — one place for the whole app. The `/api/auth/login`
 * call itself can 401 (bad credentials) and must NOT redirect, hence the
 * pathname guard.
 */
api.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      clearAuthToken()
      const alreadyOnLogin =
        typeof window !== 'undefined' &&
        window.location.pathname === LOGIN_PATH
      if (!alreadyOnLogin) {
        window.location.assign(LOGIN_PATH)
      }
    }
    return Promise.reject(error)
  },
)

export function isAxiosError(error: unknown): error is AxiosError {
  return axios.isAxiosError(error)
}
