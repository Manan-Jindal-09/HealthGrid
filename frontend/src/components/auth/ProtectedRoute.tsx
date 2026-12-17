import { Navigate, Outlet, useLocation } from 'react-router'
import { useAuth } from '../../hooks/useAuth'
import { FullPageLoader } from '../ui/FullPageLoader'

/**
 * Layout route: renders its child routes only for signed-in users.
 * Visitors are sent to /login, which brings them back here after signing in.
 *
 * This is a convenience for the UI. The backend checks the token and role on
 * every request, so hiding pages here is never the security boundary.
 */
export function ProtectedRoute() {
  const { status, notice } = useAuth()
  const location = useLocation()

  if (status === 'loading') return <FullPageLoader label="Checking your session…" />
  if (status === 'unauthenticated') {
    // notice: why the session ended (password changed, session expired), if known.
    return <Navigate to="/login" replace state={{ from: location.pathname, notice }} />
  }
  return <Outlet />
}
