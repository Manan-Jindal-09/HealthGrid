import { Navigate, Outlet, useLocation } from 'react-router'
import { useAuth } from '../../hooks/useAuth'
import { canAccessPath, ROLE_HOME } from '../../types/auth'
import { FullPageLoader } from '../ui/FullPageLoader'

/**
 * Layout route for sign-in and sign-up pages. Once the user is signed in
 * (including right after a successful login), it sends them on: back to the
 * page they originally wanted if their role may open it, otherwise to their
 * role's home page.
 */
export function GuestOnlyRoute() {
  const { status, user } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <FullPageLoader label="Checking your session…" />
  if (user) {
    const from = (location.state as { from?: string } | null)?.from
    const target = from && canAccessPath(user.role, from) ? from : ROLE_HOME[user.role]
    return <Navigate to={target} replace />
  }
  return <Outlet />
}
