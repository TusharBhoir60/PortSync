import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError, UNAUTHORIZED_EVENT } from '../api/client'
import { hasSession, login as loginRequest, logout as clearSession, verifySession } from '../api/services/auth'
import type { LoginRequest } from '../types/api'

export type AuthStatus = 'checking' | 'authenticated' | 'unauthenticated' | 'unavailable'

interface AuthContextValue {
  status: AuthStatus
  /** No current-user endpoint exists, so identity and role are intentionally unavailable. */
  user: null
  error: string | null
  login: (credentials: LoginRequest) => Promise<void>
  logout: () => void
  retrySessionCheck: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Could not verify the PortSync session.'
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>(() => hasSession() ? 'checking' : 'unauthenticated')
  const [error, setError] = useState<string | null>(null)

  const retrySessionCheck = useCallback(async () => {
    if (!hasSession()) {
      setStatus('unauthenticated')
      setError(null)
      return
    }
    setStatus('checking')
    setError(null)
    try {
      await verifySession()
      setStatus('authenticated')
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) {
        setStatus('unauthenticated')
        return
      }
      setStatus('unavailable')
      setError(errorMessage(reason))
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const onUnauthorized = () => {
      setStatus('unauthenticated')
      setError(null)
    }
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    if (hasSession()) {
      void verifySession(controller.signal).then(() => {
        if (!controller.signal.aborted) setStatus('authenticated')
      }).catch((reason: unknown) => {
        if (controller.signal.aborted) return
        if (reason instanceof ApiError && reason.status === 401) {
          setStatus('unauthenticated')
        } else {
          setStatus('unavailable')
          setError(errorMessage(reason))
        }
      })
    }
    return () => {
      controller.abort()
      window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    }
  }, [])

  const login = useCallback(async (credentials: LoginRequest) => {
    setStatus('checking')
    setError(null)
    try {
      await loginRequest(credentials)
      setStatus('authenticated')
    } catch (reason) {
      setStatus('unauthenticated')
      throw reason
    }
  }, [])

  const logout = useCallback(() => {
    clearSession()
    setError(null)
    setStatus('unauthenticated')
  }, [])

  const value = useMemo<AuthContextValue>(() => ({
    status,
    user: null,
    error,
    login,
    logout,
    retrySessionCheck,
  }), [status, error, login, logout, retrySessionCheck])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}
