/** Mirrors backend/app/modules/health/schemas.py. Keep both in sync. */

export type DependencyStatus = 'up' | 'down'
export type OverallStatus = 'healthy' | 'degraded'

export interface DependencyHealth {
  status: DependencyStatus
  latency_ms: number | null
  details: Record<string, string>
  error: string | null
}

export interface HealthResponse {
  status: OverallStatus
  service: string
  version: string
  environment: string
  timestamp: string
  dependencies: {
    database: DependencyHealth
    redis: DependencyHealth
  }
}
