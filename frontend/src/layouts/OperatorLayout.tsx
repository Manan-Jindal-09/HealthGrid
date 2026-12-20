import { LayoutDashboard, ListChecks, UserRound } from 'lucide-react'
import { PortalLayout, type PortalNavItem } from './PortalLayout'

const NAV: PortalNavItem[] = [
  { to: '/operator/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/operator/assignments', label: 'Assignments', icon: ListChecks },
  { to: '/operator/profile', label: 'My profile', icon: UserRound },
]

/** Ambulance operator view: a role-protected area of the same app, not a separate portal. */
export default function OperatorLayout() {
  return <PortalLayout name="Operator View" items={NAV} />
}
