import { createContext } from 'react'
import type { CurrentUser } from '../types/auth'

export type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated'

/** Why the last session ended; the sign-in page shows it. */
export interface SignOutNotice {
  tone: 'success' | 'info' | 'warning'
  message: string
}

export interface AuthContextValue {
  /** "loading" until the startup session restore has finished. */
  status: AuthStatus
  user: CurrentUser | null
  /** Set when the session ended for a reason worth telling the user. */
  notice: SignOutNotice | null
  /** Signs in and loads the user. Throws ApiError on failure. */
  login: (email: string, password: string, rememberMe: boolean) => Promise<CurrentUser>
  /** Ends the session on the server (best effort) and locally. */
  logout: () => Promise<void>
  /** Reloads the user from GET /api/auth/me (e.g. after a profile change). */
  refreshUser: () => Promise<void>
  /**
   * Forgets the session locally without an API call (the server already ended
   * it). Protected pages then redirect to /login, showing the notice if given.
   */
  clearSession: (notice?: SignOutNotice) => void
}

/** Created here, provided by <AuthProvider> (AuthContext.tsx), read with useAuth(). */
export const AuthContext = createContext<AuthContextValue | null>(null)
