import { ChevronDown, type LucideIcon } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'

export interface PortalNavItem {
  to: string
  label: string
  icon: LucideIcon
  /** Match the path exactly (for parents of other items, e.g. /hospital/resources). */
  end?: boolean
  /** Visually emphasised item (e.g. "New emergency request"). */
  highlight?: boolean
}

function linkClass(highlight: boolean) {
  return ({ isActive }: { isActive: boolean }): string =>
    `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
      isActive
        ? 'bg-brand-50 text-brand-800'
        : highlight
          ? 'text-red-700 hover:bg-red-50'
          : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
    }`
}

/** Portal shell: section navigation as a sidebar on desktop and a menu on mobile. */
export function PortalLayout({ name, items, aside }: { name: string; items: PortalNavItem[]; aside?: ReactNode }) {
  const [open, setOpen] = useState(false)
  const location = useLocation()
  const current = items.find((item) =>
    item.end ? location.pathname === item.to : location.pathname.startsWith(item.to),
  )

  const links = (
    <ul className="space-y-1">
      {items.map(({ to, label, icon: Icon, end, highlight }) => (
        <li key={to}>
          <NavLink to={to} end={end} className={linkClass(Boolean(highlight))} onClick={() => setOpen(false)}>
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
        <p className="px-3 text-xs font-semibold uppercase tracking-wide text-slate-500">{name}</p>
        <nav aria-label={name} className="sticky top-24 mt-3">
          {links}
          {aside}
        </nav>
      </aside>

      <div className="mb-6 lg:hidden">
        <button
          type="button"
          aria-expanded={open}
          aria-controls="portal-section-nav"
          onClick={() => setOpen((value) => !value)}
          className="flex w-full items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 shadow-sm"
        >
          <span>
            <span className="text-slate-500">{name} ·</span> {current?.label ?? 'Sections'}
          </span>
          <ChevronDown className={`size-4 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
        </button>
        {open && (
          <nav
            id="portal-section-nav"
            aria-label={`${name} sections`}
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
