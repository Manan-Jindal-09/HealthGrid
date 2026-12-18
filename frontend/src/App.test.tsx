import { screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './services/api'
import * as authService from './services/auth.service'
import * as healthService from './services/health.service'
import { NO_SESSION, renderApp } from './test/utils'
import type { HealthResponse } from './types/health'

vi.mock('./services/auth.service')

const HEALTHY: HealthResponse = {
  status: 'healthy',
  service: 'HealthGrid API',
  version: '0.1.0',
  environment: 'test',
  timestamp: '2026-12-17T00:00:00Z',
  dependencies: {
    database: {
      status: 'up',
      latency_ms: 3.2,
      details: { postgres_version: '16.9', postgis_version: '3.5.2' },
      error: null,
    },
    redis: { status: 'up', latency_ms: 1.1, details: { redis_version: '7.4.5' }, error: null },
  },
}

describe('HealthGrid app shell', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
  })

  it('renders the landing page with real health data from the service', async () => {
    vi.spyOn(healthService, 'fetchHealth').mockResolvedValue(HEALTHY)

    renderApp('/')

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Find the right hospital')
    expect(await screen.findByText('All systems operational')).toBeInTheDocument()
    expect(screen.getByText(/postgres 16\.9 · postgis 3\.5\.2/)).toBeInTheDocument()
    expect(screen.getByText(/redis 7\.4\.5/)).toBeInTheDocument()
  })

  it('marks every delivered portal and capability as available, none as planned', async () => {
    vi.spyOn(healthService, 'fetchHealth').mockResolvedValue(HEALTHY)
    renderApp('/')
    expect(await screen.findByText('All systems operational')).toBeInTheDocument()
    expect(screen.queryByText(/Planned · Stage/)).not.toBeInTheDocument()
    expect(screen.getAllByText('Available').length).toBeGreaterThanOrEqual(3)
  })

  it('offers sign-in and registration to visitors', async () => {
    vi.spyOn(healthService, 'fetchHealth').mockResolvedValue(HEALTHY)
    renderApp('/')
    expect(await screen.findByRole('link', { name: 'Create patient account' })).toHaveAttribute(
      'href',
      '/register',
    )
    expect(screen.getAllByRole('link', { name: 'Sign in' })[0]).toHaveAttribute('href', '/login')
  })

  it('shows a degraded state when a dependency is down', async () => {
    vi.spyOn(healthService, 'fetchHealth').mockResolvedValue({
      ...HEALTHY,
      status: 'degraded',
      dependencies: {
        ...HEALTHY.dependencies,
        redis: {
          status: 'down',
          latency_ms: 2,
          details: {},
          error: 'Cannot reach Redis (ConnectionError).',
        },
      },
    })

    renderApp('/')

    expect(await screen.findByText('Degraded')).toBeInTheDocument()
    expect(screen.getByText('Cannot reach Redis (ConnectionError).')).toBeInTheDocument()
    expect(screen.getByText('Down')).toBeInTheDocument()
  })

  it('shows an error state when the backend is unreachable', async () => {
    vi.spyOn(healthService, 'fetchHealth').mockRejectedValue(
      new ApiError('Cannot reach the HealthGrid API. Is the backend running?', null, 'network_error'),
    )

    renderApp('/')

    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unavailable')
    expect(screen.getByText('Offline')).toBeInTheDocument()
  })

  it('renders a 404 page for unknown routes', async () => {
    renderApp('/does-not-exist')
    expect(await screen.findByRole('heading', { level: 1 })).toHaveTextContent('Page not found')
  })
})
