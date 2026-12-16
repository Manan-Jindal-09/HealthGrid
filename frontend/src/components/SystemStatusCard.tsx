import { Database, RefreshCw, Server, Zap } from 'lucide-react'
import type { ReactNode } from 'react'
import { useBackendHealth } from '../hooks/useBackendHealth'
import { API_BASE_URL } from '../services/apiClient'
import type { DependencyHealth } from '../types/health'
import { Card } from './ui/Card'
import { StatusBadge, type StatusTone } from './ui/StatusBadge'

interface StatusRowProps {
  icon: ReactNode
  name: string
  description: string
  tone: StatusTone
  label: string
}

function StatusRow({ icon, name, description, tone, label }: StatusRowProps) {
  return (
    <li className="flex items-center justify-between gap-4 py-3">
      <div className="flex min-w-0 items-center gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-700">
          {icon}
        </span>
        <div className="min-w-0">
          <p className="text-sm font-semibold text-slate-900">{name}</p>
          <p className="truncate text-xs text-slate-500">{description}</p>
        </div>
      </div>
      <StatusBadge tone={tone} label={label} />
    </li>
  )
}

function describeDependency(dep: DependencyHealth, versionKeys: string[]): string {
  if (dep.status === 'down') return dep.error ?? 'Unavailable'
  const versions = versionKeys
    .map((key) => dep.details[key] && `${key.replace('_version', '')} ${dep.details[key]}`)
    .filter(Boolean)
    .join(' · ')
  const latency = dep.latency_ms !== null ? ` · ${dep.latency_ms} ms` : ''
  return `${versions}${latency}`
}

function dependencyBadge(dep: DependencyHealth): { tone: StatusTone; label: string } {
  return dep.status === 'up'
    ? { tone: 'success', label: 'Connected' }
    : { tone: 'danger', label: 'Down' }
}

/**
 * Live connectivity panel. Every value shown here comes from the real
 * GET /api/health response; nothing is hard-coded.
 */
export function SystemStatusCard() {
  const { state, isRefreshing, lastCheckedAt, refresh } = useBackendHealth()

  const overall: { tone: StatusTone; label: string } =
    state.phase === 'loading'
      ? { tone: 'pending', label: 'Checking…' }
      : state.phase === 'error'
        ? { tone: 'danger', label: 'Offline' }
        : state.data.status === 'healthy'
          ? { tone: 'success', label: 'All systems operational' }
          : { tone: 'warning', label: 'Degraded' }

  return (
    <Card className="p-6" role="region" aria-labelledby="system-status-title">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="system-status-title" className="text-base font-semibold text-slate-900">
            Platform status
          </h2>
          <p className="mt-1 text-xs text-slate-500">
            Live result of <code className="font-mono">GET {API_BASE_URL}/health</code>
          </p>
        </div>
        <div aria-live="polite">
          <StatusBadge tone={overall.tone} label={overall.label} />
        </div>
      </div>

      {state.phase === 'loading' && (
        <ul className="mt-4 space-y-3" aria-busy="true" aria-label="Loading status">
          {[0, 1, 2].map((i) => (
            <li key={i} className="h-12 animate-pulse rounded-lg bg-slate-100" />
          ))}
        </ul>
      )}

      {state.phase === 'error' && (
        <div role="alert" className="mt-4 rounded-xl border border-red-200 bg-red-50 p-4">
          <p className="text-sm font-semibold text-red-800">Backend unavailable</p>
          <p className="mt-1 text-sm text-red-700">{state.error.message}</p>
          {import.meta.env.DEV && (
            <p className="mt-2 text-xs text-red-700/80">
              Start it from <code className="font-mono">backend/</code> with{' '}
              <code className="font-mono">uvicorn app.main:app --reload</code>
            </p>
          )}
        </div>
      )}

      {state.phase === 'success' && (
        <ul className="mt-2 divide-y divide-slate-100">
          <StatusRow
            icon={<Server className="size-4" aria-hidden="true" />}
            name="Backend API"
            description={`${state.data.service} v${state.data.version} · ${state.data.environment}`}
            tone="success"
            label="Reachable"
          />
          <StatusRow
            icon={<Database className="size-4" aria-hidden="true" />}
            name="PostgreSQL + PostGIS"
            description={describeDependency(state.data.dependencies.database, [
              'postgres_version',
              'postgis_version',
            ])}
            {...dependencyBadge(state.data.dependencies.database)}
          />
          <StatusRow
            icon={<Zap className="size-4" aria-hidden="true" />}
            name="Redis"
            description={describeDependency(state.data.dependencies.redis, ['redis_version'])}
            {...dependencyBadge(state.data.dependencies.redis)}
          />
        </ul>
      )}

      <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-4">
        <p className="text-xs text-slate-500">
          {lastCheckedAt ? `Last checked ${lastCheckedAt.toLocaleTimeString()}` : 'Not checked yet'}
        </p>
        <button
          type="button"
          onClick={refresh}
          disabled={isRefreshing}
          className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium text-brand-700 hover:bg-brand-50 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <RefreshCw className={`size-4 ${isRefreshing ? 'animate-spin' : ''}`} aria-hidden="true" />
          Refresh
        </button>
      </div>
    </Card>
  )
}
