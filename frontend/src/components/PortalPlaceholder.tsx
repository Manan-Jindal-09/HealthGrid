import { ArrowLeft, Construction } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useAuth } from '../hooks/useAuth'
import { Card } from './ui/Card'
import { StageBadge } from './ui/StageBadge'

interface PortalPlaceholderProps {
  icon: ReactNode
  title: string
  audience: string
  description: string
  stage: number
  plannedCapabilities: string[]
}

/**
 * Honest placeholder for a portal that is not implemented yet. It lists what
 * is planned and which stage delivers it; it never simulates working features.
 */
export function PortalPlaceholder({
  icon,
  title,
  audience,
  description,
  stage,
  plannedCapabilities,
}: PortalPlaceholderProps) {
  const { user } = useAuth()
  return (
    <div className="mx-auto max-w-3xl">
      <Link
        to="/"
        className="inline-flex items-center gap-1.5 rounded text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to overview
      </Link>

      <Card className="mt-4 p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-center gap-4">
            <span className="flex size-12 items-center justify-center rounded-xl bg-brand-50 text-brand-700">
              {icon}
            </span>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
              <p className="text-sm text-slate-500">{audience}</p>
            </div>
          </div>
          <StageBadge stage={stage} />
        </div>

        <p className="mt-6 text-slate-600">{description}</p>

        <div className="mt-6 flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <Construction className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <p>
            {user ? `You are signed in as ${user.full_name}. ` : ''}
            This portal’s features are delivered in Stage {stage}. Until then this page lists what
            is planned; nothing here is simulated.
          </p>
        </div>

        <h2 className="mt-8 text-sm font-semibold uppercase tracking-wide text-slate-500">
          Planned capabilities
        </h2>
        <ul className="mt-3 grid gap-2 sm:grid-cols-2">
          {plannedCapabilities.map((capability) => (
            <li
              key={capability}
              className="rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700"
            >
              {capability}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
