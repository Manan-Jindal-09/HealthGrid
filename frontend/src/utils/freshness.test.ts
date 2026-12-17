import { describe, expect, it } from 'vitest'
import { applyResourceEvent } from '../services/realtime/realtime.events'
import type { EventEnvelope } from '../services/realtime/realtime.types'
import { makeResource } from '../test/fixtures'
import { currentFreshness, freshnessOf } from './freshness'

const NOW = Date.parse('2026-12-18T12:00:00Z')
const minutesAgo = (minutes: number) => new Date(NOW - minutes * 60000).toISOString()

describe('freshness (same thresholds as the backend)', () => {
  it('derives fresh / aging / stale / unknown from the update time only', () => {
    expect(freshnessOf(minutesAgo(5), NOW)).toBe('fresh')
    expect(freshnessOf(minutesAgo(30), NOW)).toBe('fresh')
    expect(freshnessOf(minutesAgo(31), NOW)).toBe('aging')
    expect(freshnessOf(minutesAgo(120), NOW)).toBe('aging')
    expect(freshnessOf(minutesAgo(121), NOW)).toBe('stale')
    expect(freshnessOf(null, NOW)).toBe('unknown')
  })

  it('ages a label as time passes but never shows it fresher than the server', () => {
    expect(currentFreshness('fresh', minutesAgo(200), NOW)).toBe('stale') // no event needed
    expect(currentFreshness('stale', minutesAgo(1), NOW)).toBe('stale') // clock skew safe
    expect(currentFreshness('aging', undefined, NOW)).toBe('aging')
  })
})

function event(type: EventEnvelope['event_type'], data: Record<string, unknown>): EventEnvelope {
  return { event_id: crypto.randomUUID(), event_type: type, event_version: 1, timestamp: '', data }
}

describe('applyResourceEvent', () => {
  const row = makeResource({ id: 'r1', version: 3 })
  const payload = {
    resource_id: 'r1',
    hospital_id: 'hospital-1',
    resource_name: 'ICU beds',
    unit: 'beds',
    total_quantity: 20,
    occupied_quantity: 10,
    reserved_quantity: 2,
    out_of_service_quantity: 1,
    available_quantity: 7,
    operational_status: null,
    verification_status: 'hospital_reported',
    freshness_status: 'fresh',
    last_updated_at: '2026-12-18T12:00:00Z',
    last_verified_at: null,
    is_active: true,
  }

  it('patches the row with server-calculated values for a newer version', () => {
    const result = applyResourceEvent([row], event('resource.availability_changed', { ...payload, version: 4 }))
    expect(result.outcome).toBe('patched')
    expect(result.rows[0]).toMatchObject({ available_quantity: 7, occupied_quantity: 10, version: 4 })
  })

  it('never applies an older or already applied version', () => {
    expect(applyResourceEvent([row], event('resource.updated', { ...payload, version: 2 })).outcome).toBe('ignored')
    expect(applyResourceEvent([row], event('resource.updated', { ...payload, version: 3 })).outcome).toBe('ignored')
  })

  it('applies verification changes at the same version and reloads for unknown rows', () => {
    const verified = applyResourceEvent(
      [row],
      event('resource.verification_changed', { ...payload, version: 3, verification_status: 'verified' }),
    )
    expect(verified.rows[0].verification_status).toBe('verified')
    expect(applyResourceEvent([row], event('resource.created', { ...payload, resource_id: 'new', version: 1 })).outcome).toBe(
      'reload',
    )
  })
})
