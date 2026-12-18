/** Mirrors backend/app/modules/ambulances/schemas.py (Stage 7). */
import type { UserRole } from './auth'
import type { EmergencyPriority, EmergencyRequestType } from './emergency'

export type AmbulanceType = 'bls' | 'als' | 'patient_transport' | 'other'
export type AmbulanceStatus =
  | 'available'
  | 'assigned'
  | 'en_route_to_pickup'
  | 'at_pickup'
  | 'transporting'
  | 'at_hospital'
  | 'out_of_service'
export type AmbulanceCapability =
  | 'basic_first_aid'
  | 'oxygen'
  | 'stretcher'
  | 'cardiac_monitor'
  | 'defibrillator'
  | 'advanced_life_support'
  | 'wheelchair_access'
export type OperatorStatus = 'available' | 'assigned' | 'on_trip' | 'offline' | 'suspended'
export type AssignmentStatus =
  | 'pending_operator_acceptance'
  | 'accepted'
  | 'rejected'
  | 'en_route_to_pickup'
  | 'arrived_at_pickup'
  | 'patient_onboard'
  | 'en_route_to_hospital'
  | 'arrived_at_hospital'
  | 'completed'
  | 'cancelled'
export type AssignmentAction =
  | 'accept'
  | 'reject'
  | 'start'
  | 'arrive_pickup'
  | 'onboard'
  | 'depart'
  | 'arrive_hospital'
  | 'complete'
  | 'cancel'

export const AMBULANCE_TYPE_LABELS: Record<AmbulanceType, string> = {
  bls: 'Basic Life Support (BLS)',
  als: 'Advanced Life Support (ALS)',
  patient_transport: 'Patient transport',
  other: 'Other',
}

export const CAPABILITY_LABELS: Record<AmbulanceCapability, string> = {
  basic_first_aid: 'Basic first aid',
  oxygen: 'Oxygen support',
  stretcher: 'Stretcher',
  cardiac_monitor: 'Cardiac monitor',
  defibrillator: 'Defibrillator',
  advanced_life_support: 'Advanced life support equipment',
  wheelchair_access: 'Wheelchair access',
}

export const AMBULANCE_STATUS_LABELS: Record<AmbulanceStatus, string> = {
  available: 'Available',
  assigned: 'Assigned',
  en_route_to_pickup: 'En route to patient',
  at_pickup: 'At pickup',
  transporting: 'Transporting patient',
  at_hospital: 'At hospital',
  out_of_service: 'Out of service',
}

export const OPERATOR_STATUS_LABELS: Record<OperatorStatus, string> = {
  available: 'On duty',
  assigned: 'Assigned',
  on_trip: 'On a trip',
  offline: 'Off duty',
  suspended: 'Suspended',
}

export const ASSIGNMENT_STATUS_LABELS: Record<AssignmentStatus, string> = {
  pending_operator_acceptance: 'Waiting for the crew to accept',
  accepted: 'Accepted by the crew',
  rejected: 'Declined by the crew',
  en_route_to_pickup: 'On the way to the patient',
  arrived_at_pickup: 'Arrived at the pickup location',
  patient_onboard: 'Patient on board',
  en_route_to_hospital: 'On the way to the hospital',
  arrived_at_hospital: 'Arrived at the hospital',
  completed: 'Trip completed',
  cancelled: 'Cancelled',
}

/** Button labels for the state machine actions. */
export const ACTION_LABELS: Record<AssignmentAction, string> = {
  accept: 'Accept assignment',
  reject: 'Decline assignment',
  start: 'Start: drive to patient',
  arrive_pickup: 'Arrived at pickup',
  onboard: 'Patient on board',
  depart: 'Depart for hospital',
  arrive_hospital: 'Arrived at hospital',
  complete: 'Complete trip',
  cancel: 'Cancel assignment',
}

/** Progress order shown as a stepper (rejected/cancelled are shown separately). */
export const TRIP_STEPS: AssignmentStatus[] = [
  'pending_operator_acceptance',
  'accepted',
  'en_route_to_pickup',
  'arrived_at_pickup',
  'patient_onboard',
  'en_route_to_hospital',
  'arrived_at_hospital',
  'completed',
]

export interface GeoPoint {
  latitude: number
  longitude: number
}

export interface LastLocation extends GeoPoint {
  accuracy_m: number | null
  heading: number | null
  speed_mps: number | null
  recorded_at: string | null
  received_at: string
  age_seconds: number
  is_stale: boolean
}

export interface OperatorRef {
  id: string
  full_name: string
  status: OperatorStatus
}

export interface AmbulanceBrief {
  id: string
  ambulance_number: string
  ambulance_type: AmbulanceType
  capabilities: AmbulanceCapability[]
  status: AmbulanceStatus
}

export interface HospitalBrief {
  id: string
  name: string
  address_line: string | null
  city: string | null
}

export interface Ambulance {
  id: string
  ambulance_number: string
  vehicle_registration_number: string
  ambulance_type: AmbulanceType
  capacity: number
  capabilities: AmbulanceCapability[]
  status: AmbulanceStatus
  is_active: boolean
  is_simulated: boolean
  operator: OperatorRef | null
  base_location: GeoPoint | null
  last_location: LastLocation | null
  active_assignment_id: string | null
  version: number
  created_at: string
  updated_at: string
}

export interface AmbulanceCreate {
  ambulance_number: string
  vehicle_registration_number: string
  ambulance_type: AmbulanceType
  capacity: number
  capabilities: AmbulanceCapability[]
  base_latitude?: number
  base_longitude?: number
}

export interface FleetOperator {
  id: string
  full_name: string
  email: string
  phone: string | null
  license_number: string | null
  status: OperatorStatus
  suspended_reason: string | null
  ambulance_id: string | null
  ambulance_number: string | null
  active_assignment_id: string | null
}

export interface OperatorProfile {
  id: string
  full_name: string
  email: string
  phone: string | null
  license_number: string | null
  status: OperatorStatus
  suspended_reason: string | null
  hospital: HospitalBrief | null
  ambulance: AmbulanceBrief | null
  active_assignment_id: string | null
}

export interface EligibleAmbulance {
  ambulance: AmbulanceBrief
  operator: OperatorRef | null
  eligible: boolean
  reasons: string[]
  missing_capabilities: AmbulanceCapability[]
  distance_km: number | null
  location_source: 'gps' | 'station' | null
  location_age_seconds: number | null
}

export interface EligibleAmbulances {
  request_id: string
  request_number: string
  required_capabilities: AmbulanceCapability[]
  ambulance_type: AmbulanceType | null
  items: EligibleAmbulance[]
  gps_stale_after_seconds: number
}

export interface AssignmentSummary {
  id: string
  status: AssignmentStatus
  is_active: boolean
  request_id: string
  request_number: string
  ambulance_number: string
  ambulance_type: AmbulanceType
  hospital_name: string
  assigned_at: string
  updated_at: string
}

export interface AssignmentHistoryEntry {
  previous_status: AssignmentStatus | null
  new_status: AssignmentStatus
  actor_role: UserRole | null
  actor_label: string
  reason: string | null
  created_at: string
}

export interface AssignmentDetail {
  id: string
  status: AssignmentStatus
  is_active: boolean
  viewer_role: UserRole
  request: { id: string; request_number: string; request_type: EmergencyRequestType; priority: EmergencyPriority }
  /** Where the trip goes (can change through an approved destination change). */
  hospital: HospitalBrief
  /** The hospital that dispatched the ambulance and owns the trip. */
  dispatching_hospital: HospitalBrief
  destination_changed_at: string | null
  can_request_destination_change: boolean
  ambulance: AmbulanceBrief
  operator: { full_name: string; phone: string | null } | null
  pickup: GeoPoint & { address: string | null }
  destination: GeoPoint
  patient_contact: { full_name: string; contact_phone: string } | null
  required_capabilities: AmbulanceCapability[]
  dispatch_note: string | null
  assigned_at: string
  respond_by: string | null
  accepted_at: string | null
  departed_at: string | null
  arrived_at_pickup_at: string | null
  pickup_confirmed_at: string | null
  arrived_at: string | null
  completed_at: string | null
  rejected_at: string | null
  rejection_reason: string | null
  cancelled_at: string | null
  cancellation_reason: string | null
  tracking_allowed: boolean
  last_location: LastLocation | null
  gps_stale_after_seconds: number
  allowed_actions: AssignmentAction[]
  history: AssignmentHistoryEntry[]
  version: number
}

export interface PatientAmbulanceStatus {
  request_id: string
  ambulance_requested_at: string | null
  can_request: boolean
  assignment: AssignmentSummary | null
}

export interface LocationUpdate {
  latitude: number
  longitude: number
  accuracy_meters: number
  heading?: number | null
  speed_mps?: number | null
  recorded_at: string
}

export interface LocationResult {
  accepted: boolean
  reason: 'stale' | 'out_of_order' | 'inaccurate' | null
  server_received_at: string
  next_interval_seconds: number
}

export interface RouteLeg {
  from_label: string
  to_label: string
  straight_line_km: number
  road_distance_km: number | null
  duration_minutes: number | null
}

export interface RouteInfo {
  assignment_id: string
  phase: 'to_pickup' | 'to_hospital' | 'closed'
  ambulance_position: LastLocation | null
  pickup: GeoPoint
  destination: GeoPoint
  provider: 'osrm' | null
  available: boolean
  geometry: [number, number][]
  legs: RouteLeg[]
  eta_minutes_to_pickup: number | null
  eta_minutes_to_hospital: number | null
  traffic_aware: boolean
  calculated_at: string
  note: string
}

// ----- Destination changes (Stage 9) -----

export type DestinationChangeStatus = 'pending' | 'approved' | 'rejected' | 'cancelled' | 'superseded'

export const DESTINATION_CHANGE_STATUS_LABELS: Record<DestinationChangeStatus, string> = {
  pending: 'Waiting for review',
  approved: 'Approved',
  rejected: 'Rejected',
  cancelled: 'Withdrawn',
  superseded: 'Closed automatically',
}

export interface DestinationOption {
  hospital_id: string
  name: string
  city: string | null
  hospital_type: string
  emergency_services_available: boolean
  straight_line_km: number | null
  is_simulated: boolean
}

export interface DestinationTripBrief {
  ambulance_number: string
  ambulance_type: AmbulanceType
  assignment_status: AssignmentStatus
  request_number: string
  request_type: string
  priority: string
  required_capabilities: AmbulanceCapability[]
  straight_line_km_to_proposed: number | null
  distance_from: 'ambulance' | 'pickup' | null
}

export interface DestinationChange {
  id: string
  assignment_id: string
  status: DestinationChangeStatus
  current_hospital: HospitalBrief
  proposed_hospital: HospitalBrief
  requester_role: UserRole
  requester_label: string
  reason: string
  reviewer_label: string | null
  review_reason: string | null
  requested_at: string
  reviewed_at: string | null
  version: number
  can_cancel: boolean
  can_approve: boolean
  can_reject: boolean
  trip: DestinationTripBrief | null
  /** Only on an approval response: whether a road route could be recalculated. */
  route_available: boolean | null
}
