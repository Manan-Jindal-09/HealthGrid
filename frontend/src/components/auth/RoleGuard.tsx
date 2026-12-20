import { Navigate, Outlet, useLocation } from 'react-router'
import { useAuth } from '../../hooks/useAuth'
import type { UserRole } from '../../types/auth'

interface RoleGuardProps {
  allow: UserRole[]
}

/**
 * Layout route inside <ProtectedRoute>: only the listed roles may continue.
 * Others see the "not permitted" page, which links to their own portal.
 */
export function RoleGuard({ allow }: RoleGuardProps) {
  const { user } = useAuth()
  const location = useLocation()

  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (!allow.includes(user.role)) {
    return <Navigate to="/forbidden" replace state={{ from: location.pathname }} />
  }
  return <Outlet />
}
