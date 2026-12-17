import type { Resource } from '../../types/resource'
import type { EventEnvelope, ResourceEventData } from './realtime.types'

/**
 * Apply a resource event from the hospital's private channel to the loaded list.
 *
 * - Unknown row (e.g. created in another tab): ``reload``.
 * - Event older than the row (``version`` lower): ignored, never overwrites newer data.
 * - Otherwise the row is patched with the server-calculated values at once; the page
 *   still re-reads the list shortly after for fields events do not carry.
 */
export function applyResourceEvent(
  rows: Resource[],
  event: EventEnvelope,
): { rows: Resource[]; outcome: 'patched' | 'ignored' | 'reload' } {
  const data = event.data as unknown as ResourceEventData
  const index = rows.findIndex((row) => row.id === data.resource_id)
  if (index === -1) return { rows, outcome: 'reload' }
  const row = rows[index]
  if (data.version < row.version) return { rows, outcome: 'ignored' }
  if (data.version === row.version && event.event_type !== 'resource.verification_changed') {
    return { rows, outcome: 'ignored' } // already have this version (e.g. our own save)
  }
  const patched: Resource = {
    ...row,
    resource_name: data.resource_name,
    unit: data.unit,
    total_quantity: data.total_quantity ?? row.total_quantity,
    occupied_quantity: data.occupied_quantity ?? row.occupied_quantity,
    reserved_quantity: data.reserved_quantity ?? row.reserved_quantity,
    out_of_service_quantity: data.out_of_service_quantity ?? row.out_of_service_quantity,
    available_quantity: data.available_quantity ?? row.available_quantity,
    operational_status: (data.operational_status as Resource['operational_status']) ?? row.operational_status,
    verification_status: data.verification_status as Resource['verification_status'],
    freshness_status: data.freshness_status as Resource['freshness_status'],
    last_updated_at: data.last_updated_at,
    last_verified_at: data.last_verified_at,
    is_active: data.is_active,
    version: data.version,
  }
  const next = [...rows]
  next[index] = patched
  return { rows: next, outcome: 'patched' }
}

export function eventHospitalId(event: EventEnvelope): string | undefined {
  return (event.data as { hospital_id?: string }).hospital_id ?? undefined
}

export function eventRequestId(event: EventEnvelope): string | undefined {
  return (event.data as { request_id?: string }).request_id ?? undefined
}
