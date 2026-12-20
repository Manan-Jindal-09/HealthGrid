import { LogOut, Menu, UserRoundCog, X } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router'
import { Logo } from '../components/Logo'
import { RealtimeStatus } from '../components/RealtimeStatus'
import { useAuth } from '../hooks/useAuth'
import { ROLE_HOME, ROLE_LABELS, ROLE_PORTAL_NAME } from '../types/auth'

function navClass({ isActive }: { isActive: boolean }): string {
  return `rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
    isActive ? 'bg-brand-50 text-brand-700' : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
  }`
}

/** Shell shared by every app page: skip link, header navigation, footer. */
export default function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false)
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [signingOut, setSigningOut] = useState(false)

  // Signed-in users see only their own portal; the backend enforces the same rule.
  const navItems = [
    { to: '/', label: 'Overview', end: true },
    ...(user ? [{ to: ROLE_HOME[user.role], label: ROLE_PORTAL_NAME[user.role], end: false }] : []),
  ]

  async function handleSignOut() {
    setSigningOut(true)
    setMenuOpen(false)
    // Leave any protected page first, so its guard does not also redirect to /login.
    navigate('/', { replace: true })
    await logout()
    setSigningOut(false)
  }

  const accountActions = user ? (
    <>
      <div className="hidden text-right lg:block">
        <p className="text-sm font-medium leading-tight text-slate-900">{user.full_name}</p>
        <p className="text-xs text-slate-500">{ROLE_LABELS[user.role]}</p>
      </div>
      <NavLink to="/account" className={navClass} onClick={() => setMenuOpen(false)}>
        <span className="inline-flex items-center gap-1.5">
          <UserRoundCog className="size-4" aria-hidden="true" />
          Account
        </span>
      </NavLink>
      <button
        type="button"
        onClick={handleSignOut}
        disabled={signingOut}
        className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
      >
        <LogOut className="size-4" aria-hidden="true" />
        {signingOut ? 'Signing out…' : 'Sign out'}
      </button>
    </>
  ) : (
    <>
      <Link
        to="/login"
        onClick={() => setMenuOpen(false)}
        className="rounded-lg px-3 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-100"
      >
        Sign in
      </Link>
      <Link
        to="/register"
        onClick={() => setMenuOpen(false)}
        className="rounded-xl bg-brand-700 px-4 py-2 text-sm font-semibold text-white hover:bg-brand-800"
      >
        Create account
      </Link>
    </>
  )

  return (
    <div className="flex min-h-screen flex-col">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-white focus:px-4 focus:py-2 focus:shadow"
      >
        Skip to main content
      </a>

      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <div className="flex items-center gap-6">
            <Logo />
            <nav aria-label="Main" className="hidden md:block">
              <ul className="flex items-center gap-1">
                {navItems.map((item) => (
                  <li key={item.to}>
                    <NavLink to={item.to} end={item.end} className={navClass}>
                      {item.label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {user && <RealtimeStatus />}
            <div className="hidden items-center gap-2 md:flex">{accountActions}</div>

            <button
            type="button"
            className="rounded-lg p-2 text-slate-600 hover:bg-slate-100 md:hidden"
            aria-expanded={menuOpen}
            aria-controls="mobile-nav"
            aria-label={menuOpen ? 'Close menu' : 'Open menu'}
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
          </div>
        </div>

        {menuOpen && (
          <nav id="mobile-nav" aria-label="Mobile" className="border-t border-slate-200 md:hidden">
            <ul className="mx-auto flex max-w-6xl flex-col gap-1 px-4 py-3">
              {navItems.map((item) => (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    className={navClass}
                    onClick={() => setMenuOpen(false)}
                  >
                    {item.label}
                  </NavLink>
                </li>
              ))}
            </ul>
            <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-2 border-t border-slate-100 px-4 py-3">
              {user && (
                <p className="w-full text-sm text-slate-600">
                  Signed in as <span className="font-medium text-slate-900">{user.full_name}</span>{' '}
                  ({ROLE_LABELS[user.role]})
                </p>
              )}
              {accountActions}
            </div>
          </nav>
        )}
      </header>

      <main id="main-content" className="mx-auto w-full max-w-6xl flex-1 px-4 py-10 sm:px-6">
        <Outlet />
      </main>

      <footer className="border-t border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between sm:px-6">
          <p>HealthGrid · Healthcare resource intelligence &amp; emergency coordination</p>
          <p>
            Development build. Hospital, patient and ambulance data will be synthetic and clearly
            labelled. Not a medical device. In an emergency, call your local emergency number.
          </p>
        </div>
      </footer>
    </div>
  )
}
