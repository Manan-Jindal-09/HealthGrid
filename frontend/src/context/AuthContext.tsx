import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { setAccessToken, setSessionExpiredHandler } from '../services/api'
import * as authService from '../services/auth.service'
import type { CurrentUser } from '../types/auth'
import {
  AuthContext,
  type AuthContextValue,
  type AuthStatus,
  type SignOutNotice,
} from './auth-context'

interface AuthState {
  status: AuthStatus
  user: CurrentUser | null
  notice: SignOutNotice | null
}

const SESSION_EXPIRED: SignOutNotice = {
  tone: 'warning',
  message: 'Your session has ended. Please sign in again.',
}

/**
 * Owns the signed-in user for the whole app.
 *
 * On startup it tries to restore the session: the browser silently sends the
 * HttpOnly refresh cookie to /api/auth/refresh. If that works we load the user
 * from /api/auth/me; otherwise the visitor is simply signed out. The access
 * token itself lives only in memory inside services/api.ts.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading', user: null, notice: null })

  const clearSession = useCallback((notice?: SignOutNotice) => {
    setAccessToken(null)
    setState({ status: 'unauthenticated', user: null, notice: notice ?? null })
  }, [])

  // The API layer calls this when the session ends mid-use (refresh rejected).
  useEffect(() => {
    setSessionExpiredHandler(() => clearSession(SESSION_EXPIRED))
    return () => setSessionExpiredHandler(null)
  }, [clearSession])

  useEffect(() => {
    let cancelled = false
    async function restore() {
      try {
        // In development React runs this effect twice; refreshSession() is
        // single-flight, so both runs share one /auth/refresh request.
        await authService.restoreSession()
        if (cancelled) return
        const user = await authService.fetchCurrentUser()
        if (!cancelled) setState({ status: 'authenticated', user, notice: null })
      } catch {
        if (!cancelled) setState({ status: 'unauthenticated', user: null, notice: null })
      }
    }
    void restore()
    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (email: string, password: string, rememberMe: boolean) => {
    await authService.login(email, password, rememberMe)
    const user = await authService.fetchCurrentUser()
    setState({ status: 'authenticated', user, notice: null })
    return user
  }, [])

  const logout = useCallback(async () => {
    try {
      await authService.logout()
    } catch {
      // Even if the API is unreachable, the user expects to be signed out here.
    }
    clearSession()
  }, [clearSession])

  const refreshUser = useCallback(async () => {
    const user = await authService.fetchCurrentUser()
    setState((current) => ({ ...current, status: 'authenticated', user }))
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({ ...state, login, logout, refreshUser, clearSession }),
    [state, login, logout, refreshUser, clearSession],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
