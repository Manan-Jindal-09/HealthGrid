import {
  Ambulance,
  ArrowRightLeft,
  BedDouble,
  Building2,
  ClipboardCheck,
  History,
  LayoutDashboard,
  ScrollText,
  Siren,
  Stethoscope,
  Users,
} from 'lucide-react'
import { PortalLayout, type PortalNavItem } from './PortalLayout'

const NAV: PortalNavItem[] = [
  { to: '/hospital/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/hospital/requests', label: 'Emergency requests', icon: Siren },
  { to: '/hospital/ambulances', label: 'Ambulances', icon: Ambulance },
  { to: '/hospital/destination-requests', label: 'Destination requests', icon: ArrowRightLeft },
  { to: '/hospital/profile', label: 'Hospital profile', icon: Building2 },
  { to: '/hospital/departments', label: 'Departments', icon: Users },
  { to: '/hospital/specialists', label: 'Specialists', icon: Stethoscope },
  { to: '/hospital/resources', label: 'Resources', icon: BedDouble, end: true },
  { to: '/hospital/resources/history', label: 'Resource history', icon: History },
  { to: '/hospital/verification', label: 'Verification', icon: ClipboardCheck },
  { to: '/hospital/activity', label: 'Activity log', icon: ScrollText },
]

/** Hospital Portal shell. */
export default function HospitalLayout() {
  return <PortalLayout name="Hospital Portal" items={NAV} />
}
