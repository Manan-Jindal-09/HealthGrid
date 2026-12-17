import {
  BedDouble,
  Building2,
  ChevronDown,
  ClipboardCheck,
  History,
  LayoutDashboard,
  Stethoscope,
  Users,
  type LucideIcon,
} from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'

const NAV: { to: string; label: string; icon: LucideIcon; end?: boolean }[] = [
  { to: '/hospital/dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/hospital/profile', label: 'Hospital profile', icon: Building2 },
  { to: '/hospital/departments', label: 'Departments', icon: Users },
  { to: '/hospital/specialists', label: 'Specialists', icon: Stethoscope },
  { to: '/hospital/resources', label: 'Resources', icon: BedDouble, end: true },
  { to: '/hospital/resources/history', label: 'Resource history', icon: History },
  { to: '/hospital/verification', label: 'Verification', icon: ClipboardCheck },
]

function linkClass({ isActive }: { isActive: boolean }): string {
  return `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
    isActive ? 'bg-brand-50 text-brand-800' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
  }`
}

/** Hospital Portal shell: section navigation (sidebar on desktop, menu on mobile). */
export default function HospitalLayout() {
  const [open, setOpen] = useState(false)
  const location = useLocation()
  const current = NAV.find((item) =>
    item.end ? location.pathname === item.to : location.pathname.startsWith(item.to),
  )

  const links = (
    <ul className="space-y-1">
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <li key={to}>
          <NavLink to={to} end={end} className={linkClass} onClick={() => setOpen(false)}>
            <Icon className="size-4 shrink-0" aria-hidden="true" />
            {label}
          </NavLink>
        </li>
      ))}
    </ul>
  )

  return (
    <div className="lg:grid lg:grid-cols-[13rem_1fr] lg:gap-8">
      <aside className="hidden lg:block">
        <p className="px-3 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Hospital Portal
        </p>
        <nav aria-label="Hospital Portal" className="sticky top-24 mt-3">
          {links}
        </nav>
      </aside>

      <div className="mb-6 lg:hidden">
        <button
          type="button"
          aria-expanded={open}
          aria-controls="hospital-section-nav"
          onClick={() => setOpen((value) => !value)}
          className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 shadow-sm"
        >
          <span>
            <span className="text-slate-500">Hospital Portal ·</span> {current?.label ?? 'Sections'}
          </span>
          <ChevronDown className={`size-4 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
        </button>
        {open && (
          <nav
            id="hospital-section-nav"
            aria-label="Hospital Portal sections"
            className="mt-2 rounded-xl border border-slate-200 bg-white p-2 shadow-sm"
          >
            {links}
          </nav>
        )}
      </div>

      <div className="min-w-0">
        <Outlet />
      </div>
    </div>
  )
}
