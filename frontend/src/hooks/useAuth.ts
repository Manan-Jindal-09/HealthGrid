import { useContext } from 'react'
import { AuthContext, type AuthContextValue } from '../context/auth-context'

/** Access the signed-in user and auth actions. Must be used inside <AuthProvider>. */
export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) throw new Error('useAuth() must be used inside <AuthProvider>.')
  return context
}
