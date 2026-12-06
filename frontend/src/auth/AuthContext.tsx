import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ApiError, UNAUTHORIZED_EVENT } from '../api/client'
import { getCurrentUser, hasSession, login as loginRequest, logout as clearSession, startDemo as startDemoRequest } from '../api/services/auth'
import type { CurrentUser, LoginRequest, UserRole } from '../types/api'

export type AuthStatus = 'checking' | 'authenticated' | 'unauthenticated' | 'unavailable'

interface AuthContextValue {
  status: AuthStatus
  user: CurrentUser | null
  error: string | null
  hasRole: (role: UserRole | 'DEMO_VIEWER') => boolean
  login: (credentials: LoginRequest) => Promise<void>
  startDemo: () => Promise<void>
  logout: () => void
  retrySessionCheck: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Could not verify the PortSync identity.'
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>(() => hasSession() ? 'checking' : 'unauthenticated')
  const [user, setUser] = useState<CurrentUser | null>(null)
  const [error, setError] = useState<string | null>(null)
  const identityRequestRef = useRef<Promise<CurrentUser> | null>(null)
  const identityEpochRef = useRef(0)

  const requestIdentity = useCallback((): Promise<CurrentUser> => {
    if (!identityRequestRef.current) {
      const request = getCurrentUser()
      const tracked = request.finally(() => {
        if (identityRequestRef.current === tracked) identityRequestRef.current = null
      })
      identityRequestRef.current = tracked
    }
    return identityRequestRef.current
  }, [])

  const retrySessionCheck = useCallback(async () => {
    if (!hasSession()) {
      identityEpochRef.current += 1
      identityRequestRef.current = null
      setUser(null)
      setStatus('unauthenticated')
      setError(null)
      return
    }
    identityEpochRef.current += 1
    const requestEpoch = identityEpochRef.current
    identityRequestRef.current = null
    setUser(null)
    setStatus('checking')
    setError(null)
    try {
      const identity = await requestIdentity()
      if (identityEpochRef.current !== requestEpoch) return
      setUser(identity)
      setStatus('authenticated')
    } catch (reason) {
      if (identityEpochRef.current !== requestEpoch) return
      if (reason instanceof ApiError && reason.status === 401) {
        setUser(null)
        setStatus('unauthenticated')
        return
      }
      setUser(null)
      setStatus('unavailable')
      setError(errorMessage(reason))
    }
  }, [requestIdentity])

  useEffect(() => {
    let active = true
    const requestEpoch = identityEpochRef.current
    const onUnauthorized = () => {
      identityEpochRef.current += 1
      identityRequestRef.current = null
      setUser(null)
      setStatus('unauthenticated')
      setError(null)
    }
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    if (hasSession()) {
      setStatus('checking')
      void requestIdentity().then((identity) => {
        if (!active || identityEpochRef.current !== requestEpoch) return
        setUser(identity)
        setStatus('authenticated')
      }).catch((reason: unknown) => {
        if (!active || identityEpochRef.current !== requestEpoch) return
        if (reason instanceof ApiError && reason.status === 401) {
          setUser(null)
          setStatus('unauthenticated')
        } else {
          setUser(null)
          setStatus('unavailable')
          setError(errorMessage(reason))
        }
      })
    }
    return () => {
      active = false
      window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    }
  }, [requestIdentity])

  const startSession = useCallback(async (authenticate: () => Promise<unknown>) => {
    identityEpochRef.current += 1
    const requestEpoch = identityEpochRef.current
    identityRequestRef.current = null
    setUser(null)
    setStatus('checking')
    setError(null)
    try {
      await authenticate()
      const identity = await requestIdentity()
      if (identityEpochRef.current !== requestEpoch) return
      setUser(identity)
      setStatus('authenticated')
    } catch (reason) {
      if (identityEpochRef.current !== requestEpoch) throw reason
      setUser(null)
      if (reason instanceof ApiError && reason.status === 401) {
        setStatus('unauthenticated')
      } else {
        setStatus('unavailable')
        setError(errorMessage(reason))
      }
      throw reason
    }
  }, [requestIdentity])

  const login = useCallback((credentials: LoginRequest) => startSession(() => loginRequest(credentials)), [startSession])
  const startDemo = useCallback(() => startSession(startDemoRequest), [startSession])

  const logout = useCallback(() => {
    identityEpochRef.current += 1
    identityRequestRef.current = null
    clearSession()
    setUser(null)
    setError(null)
    setStatus('unauthenticated')
  }, [])

  const hasRole = useCallback(
    (role: UserRole | 'DEMO_VIEWER') => status === 'authenticated' && user?.role === role,
    [status, user],
  )

  const value = useMemo<AuthContextValue>(() => ({
    status,
    user,
    error,
    hasRole,
    login,
    startDemo,
    logout,
    retrySessionCheck,
  }), [status, user, error, hasRole, login, startDemo, logout, retrySessionCheck])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth must be used inside AuthProvider')
  return context
}
