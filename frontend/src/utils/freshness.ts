import { DEFAULT_FRESHNESS, type FreshnessThresholds } from '../services/realtime/realtime.types'
import type { FreshnessStatus } from '../types/resource'

/**
 * Freshness is derived from ``last_updated_at`` alone, so it changes as time
 * passes even when no event arrives. The thresholds come from the server
 * (``connection.ready``) and default to the backend defaults (30 / 120 minutes).
 * It is never a verification status.
 */
let thresholds: FreshnessThresholds = DEFAULT_FRESHNESS

export function setFreshnessThresholds(next: FreshnessThresholds): void {
  thresholds = next
}

export function getFreshnessThresholds(): FreshnessThresholds {
  return thresholds
}

const RANK: Record<FreshnessStatus, number> = { fresh: 0, aging: 1, stale: 2, unknown: 3 }

export function freshnessOf(
  updatedAt: string | null,
  now: number = Date.now(),
  limits: FreshnessThresholds = thresholds,
): FreshnessStatus {
  if (!updatedAt) return 'unknown'
  const updated = Date.parse(updatedAt)
  if (Number.isNaN(updated)) return 'unknown'
  const minutes = (now - updated) / 60000
  if (minutes <= limits.fresh_max_minutes) return 'fresh'
  if (minutes <= limits.aging_max_minutes) return 'aging'
  return 'stale'
}

/**
 * The label to show now: the server's status when the data was read, aged by the
 * time since. Never shows data as fresher than the server said (clock skew safe).
 */
export function currentFreshness(
  serverStatus: FreshnessStatus,
  updatedAt: string | null | undefined,
  now: number = Date.now(),
): FreshnessStatus {
  if (updatedAt === undefined) return serverStatus
  const local = freshnessOf(updatedAt, now)
  return RANK[local] > RANK[serverStatus] ? local : serverStatus
}
