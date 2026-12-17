/**
 * Real-time event types. Mirror of backend/app/realtime/schemas.py and events.py.
 * Events are hints: the REST API stays the source of truth.
 */

export type ConnectionState = 'idle' | 'connecting' | 'connected' | 'reconnecting' | 'disconnected' | 'error'

export type ResourceEventType =
  | 'resource.created'
  | 'resource.updated'
  | 'resource.availability_changed'
  | 'resource.verification_changed'

export type EmergencyEventType =
  | 'emergency_request.created'
  | 'emergency_request.accepted'
  | 'emergency_request.declined'
  | 'emergency_request.cancelled'
  | 'emergency_request.completed'
  | 'emergency_request.status_changed'

export type DomainEventType = ResourceEventType | EmergencyEventType | 'hospital.verification_changed'

export type ConnectionEventType =
  | 'connection.ready'
  | 'connection.error'
  | 'subscription.confirmed'
  | 'subscription.rejected'
  | 'pong'

export type EventType = DomainEventType | ConnectionEventType

export interface EventEnvelope<T = Record<string, unknown>> {
  event_id: string
  event_type: EventType
  event_version: number
  timestamp: string
  data: T
}

export interface ResourceEventData {
  hospital_id: string
  resource_id: string
  resource_type: string
  category: string
  tracking_mode: 'count' | 'status'
  resource_name: string
  unit: string
  total_quantity: number | null
  occupied_quantity: number | null
  available_quantity: number | null
  /** Present only on the hospital's own private channel. */
  reserved_quantity?: number
  out_of_service_quantity?: number
  operational_status: string | null
  verification_status: string
  freshness_status: string
  last_updated_at: string | null
  last_verified_at: string | null
  is_active: boolean
  version: number
}

/** Deliberately minimal: no description, symptoms, phone or coordinates. */
export interface EmergencyEventData {
  request_id: string
  request_number: string
  status: string
  previous_status: string | null
  request_type: string
  priority: string
  hospital_id: string | null
  updated_at: string | null
}

export interface HospitalVerificationEventData {
  hospital_id: string
  hospital_name: string
  verification_status: string
  previous_status: string | null
  action: string
  updated_at: string | null
}

export interface FreshnessThresholds {
  fresh_max_minutes: number
  aging_max_minutes: number
}

export interface ReadyEventData {
  connection_id: string
  role: string
  channels: string[]
  heartbeat_seconds: number
  freshness: FreshnessThresholds
  redis_connected: boolean
}

export const DEFAULT_FRESHNESS: FreshnessThresholds = { fresh_max_minutes: 30, aging_max_minutes: 120 }

export const RESOURCE_EVENTS: ResourceEventType[] = [
  'resource.created',
  'resource.updated',
  'resource.availability_changed',
  'resource.verification_changed',
]

export const EMERGENCY_EVENTS: EmergencyEventType[] = [
  'emergency_request.created',
  'emergency_request.accepted',
  'emergency_request.declined',
  'emergency_request.cancelled',
  'emergency_request.completed',
  'emergency_request.status_changed',
]

export const channels = {
  publicResources: 'public:resources',
  publicHospital: (id: string) => `public:hospital:${id}`,
  request: (id: string) => `request:${id}`,
}
