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

export type AmbulanceEventType =
  | 'ambulance.requested'
  | 'ambulance.updated'
  | 'ambulance.assignment_created'
  | 'ambulance.assignment_accepted'
  | 'ambulance.assignment_rejected'
  | 'ambulance.en_route_to_pickup'
  | 'ambulance.arrived_at_pickup'
  | 'ambulance.patient_onboard'
  | 'ambulance.en_route_to_hospital'
  | 'ambulance.arrived_at_hospital'
  | 'ambulance.trip_completed'
  | 'ambulance.assignment_cancelled'
  | 'ambulance.location_updated'
  | 'ambulance.destination_updated'
  | 'ambulance.route_updated'

export type DestinationChangeEventType =
  | 'destination_change.requested'
  | 'destination_change.approved'
  | 'destination_change.rejected'
  | 'destination_change.cancelled'
  | 'destination_change.superseded'

export type DomainEventType =
  | ResourceEventType
  | EmergencyEventType
  | AmbulanceEventType
  | DestinationChangeEventType
  | 'hospital.verification_changed'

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

/** Ids and status only (no coordinates, reasons or patient details). */
export interface AmbulanceAssignmentEventData {
  assignment_id: string
  request_id: string
  hospital_id: string
  ambulance_id: string
  ambulance_number: string
  status: string
  previous_status: string | null
  version: number
}

/** Sent only on the trip's own channel; rounded to ~10 m. */
export interface AmbulanceLocationEventData {
  assignment_id: string
  ambulance_id: string
  latitude: number
  longitude: number
  accuracy_m: number
  heading: number | null
  speed_mps: number | null
  recorded_at: string
  server_received_at: string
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

/** Every assignment state change (not the GPS stream). */
export const ASSIGNMENT_EVENTS: AmbulanceEventType[] = [
  'ambulance.assignment_created',
  'ambulance.assignment_accepted',
  'ambulance.assignment_rejected',
  'ambulance.en_route_to_pickup',
  'ambulance.arrived_at_pickup',
  'ambulance.patient_onboard',
  'ambulance.en_route_to_hospital',
  'ambulance.arrived_at_hospital',
  'ambulance.trip_completed',
  'ambulance.assignment_cancelled',
  'ambulance.destination_updated',
  'ambulance.route_updated',
]

export const DESTINATION_CHANGE_EVENTS: DestinationChangeEventType[] = [
  'destination_change.requested',
  'destination_change.approved',
  'destination_change.rejected',
  'destination_change.cancelled',
  'destination_change.superseded',
]

export const channels = {
  assignment: (id: string) => `assignment:${id}`,
  publicResources: 'public:resources',
  publicHospital: (id: string) => `public:hospital:${id}`,
  request: (id: string) => `request:${id}`,
}
