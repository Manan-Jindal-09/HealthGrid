import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from './services/apiClient'
import * as healthService from './services/healthService'
import type { HealthResponse } from './types/health'
import { routes } from './routes'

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

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  return render(<RouterProvider router={router} />)
}

describe('HealthGrid app shell', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('renders the landing page with real health data from the service', async () => {
    vi.spyOn(healthService, 'fetchHealth').mockResolvedValue(HEALTHY)

    renderAt('/')

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Find the right hospital')
    expect(await screen.findByText('All systems operational')).toBeInTheDocument()
    expect(screen.getByText(/postgres 16\.9 · postgis 3\.5\.2/)).toBeInTheDocument()
    expect(screen.getByText(/redis 7\.4\.5/)).toBeInTheDocument()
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

    renderAt('/')

    expect(await screen.findByText('Degraded')).toBeInTheDocument()
    expect(screen.getByText('Cannot reach Redis (ConnectionError).')).toBeInTheDocument()
    expect(screen.getByText('Down')).toBeInTheDocument()
  })

  it('shows an error state when the backend is unreachable', async () => {
    vi.spyOn(healthService, 'fetchHealth').mockRejectedValue(
      new ApiError('Cannot reach the HealthGrid API. Is the backend running?', null, 'network_error'),
    )

    renderAt('/')

    expect(await screen.findByRole('alert')).toHaveTextContent('Backend unavailable')
    expect(screen.getByText('Offline')).toBeInTheDocument()
  })

  it.each([
    ['/patient', 'Patient Portal', 'Planned · Stage 4'],
    ['/hospital', 'Hospital Portal', 'Planned · Stage 3'],
    ['/operator', 'Ambulance Operator', 'Planned · Stage 7'],
  ])('route %s renders the %s placeholder', (path, title, stage) => {
    renderAt(path)
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(title)
    expect(screen.getByText(stage)).toBeInTheDocument()
  })

  it('renders a 404 page for unknown routes', () => {
    renderAt('/does-not-exist')
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Page not found')
  })
})
