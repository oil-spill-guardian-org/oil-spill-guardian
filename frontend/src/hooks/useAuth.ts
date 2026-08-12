import { useEffect, useState, useCallback } from 'react'

const TOKEN_KEY = 'token'

interface AuthUser {
  email: string
  role?: string
}

interface AuthState {
  isAuthenticated: boolean
  user: AuthUser | null
  loading: boolean
}

/**
 * Authentication hook that checks localStorage for a JWT token.
 * 
 * - Uses localStorage key "token" exactly as specified
 * - Exposes authentication state
 * - Provides login/logout helpers
 * - Logout removes the token from localStorage
 */
export function useAuth() {
  const [authState, setAuthState] = useState<AuthState>({
    isAuthenticated: false,
    user: null,
    loading: true,
  })

  // Check for token on mount and whenever it changes
  useEffect(() => {
    const token = localStorage.getItem(TOKEN_KEY)
    
    if (token) {
      try {
        // Decode JWT to get user info
        const payload = JSON.parse(atob(token.split('.')[1]))
        setAuthState({
          isAuthenticated: true,
          user: {
            email: payload.sub || payload.email || 'unknown',
          },
          loading: false,
        })
      } catch (error) {
        // Invalid token, remove it
        localStorage.removeItem(TOKEN_KEY)
        setAuthState({
          isAuthenticated: false,
          user: null,
          loading: false,
        })
      }
    } else {
      setAuthState({
        isAuthenticated: false,
        user: null,
        loading: false,
      })
    }
  }, [])

  const login = useCallback((token: string) => {
    localStorage.setItem(TOKEN_KEY, token)
    // Trigger state update
    const decoded = JSON.parse(atob(token.split('.')[1]))
    setAuthState({
      isAuthenticated: true,
      user: {
        email: decoded.sub || decoded.email || 'unknown',
      },
      loading: false,
    })
  }, [])

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY)
    setAuthState({
      isAuthenticated: false,
      user: null,
      loading: false,
    })
  }, [])

  const refresh = useCallback(() => {
    // Re-check token from localStorage
    const token = localStorage.getItem(TOKEN_KEY)
    if (token) {
      try {
        const payload = JSON.parse(atob(token.split('.')[1]))
        setAuthState({
          isAuthenticated: true,
          user: {
            email: payload.sub || payload.email || 'unknown',
          },
          loading: false,
        })
      } catch (error) {
        localStorage.removeItem(TOKEN_KEY)
        setAuthState({
          isAuthenticated: false,
          user: null,
          loading: false,
        })
      }
    } else {
      setAuthState({
        isAuthenticated: false,
        user: null,
        loading: false,
      })
    }
  }, [])

  return {
    ...authState,
    login,
    logout,
    refresh,
    TOKEN_KEY,
  }
}
