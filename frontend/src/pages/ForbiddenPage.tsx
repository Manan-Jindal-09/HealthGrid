import { ShieldX } from 'lucide-react'
import { Link, useLocation } from 'react-router'
import { useAuth } from '../hooks/useAuth'
import { ROLE_HOME, ROLE_LABELS, ROLE_PORTAL_NAME } from '../types/auth'

/** Shown when a signed-in user opens a page their role may not use. */
export default function ForbiddenPage() {
  const { user } = useAuth()
  const from = (useLocation().state as { from?: string } | null)?.from

  return (
    <div className="mx-auto max-w-md py-16 text-center">
      <span className="mx-auto flex size-12 items-center justify-center rounded-full bg-red-50 text-red-600">
        <ShieldX className="size-6" aria-hidden="true" />
      </span>
      <p className="mt-4 text-sm font-semibold text-red-700">403</p>
      <h1 className="mt-1 text-3xl font-bold tracking-tight text-slate-900">Not permitted</h1>
      <p className="mt-3 text-slate-600">
        {user
          ? `Your ${ROLE_LABELS[user.role].toLowerCase()} account cannot open ${from ?? 'this page'}.`
          : 'You do not have access to this page.'}
      </p>
      <Link
        to={user ? ROLE_HOME[user.role] : '/'}
        className="mt-6 inline-flex rounded-xl bg-brand-700 px-5 py-3 text-sm font-semibold text-white hover:bg-brand-800"
      >
        {user ? `Go to ${ROLE_PORTAL_NAME[user.role]}` : 'Back to overview'}
      </Link>
    </div>
  )
}
