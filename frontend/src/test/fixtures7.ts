/** Synthetic ambulance fixtures for frontend tests (Stage 7). */
import type {
  Ambulance,
  AssignmentDetail,
  AssignmentSummary,
  EligibleAmbulances,
  FleetOperator,
  LastLocation,
  OperatorProfile,
  RouteInfo,
} from '../types/ambulance'

const NOW = () => new Date().toISOString()

export function makeFix(overrides: Partial<LastLocation> = {}): LastLocation {
  return {
    latitude: 18.52,
    longitude: 73.85,
    accuracy_m: 12,
    heading: null,
    speed_mps: null,
    recorded_at: NOW(),
    received_at: NOW(),
    age_seconds: 0,
    is_stale: false,
    ...overrides,
  }
}

export function makeAmbulance(overrides: Partial<Ambulance> = {}): Ambulance {
  return {
    id: 'amb-1',
    ambulance_number: 'AMB-101',
    vehicle_registration_number: 'MH12 AB 1234',
    ambulance_type: 'als',
    capacity: 1,
    capabilities: ['oxygen', 'stretcher'],
    status: 'available',
    is_active: true,
    is_simulated: true,
    operator: { id: 'op-1', full_name: 'Ravi Driver', status: 'available' },
    base_location: { latitude: 18.5, longitude: 73.8 },
    last_location: null,
    active_assignment_id: null,
    version: 1,
    created_at: NOW(),
    updated_at: NOW(),
    ...overrides,
  }
}

export function makeFleetOperator(overrides: Partial<FleetOperator> = {}): FleetOperator {
  return {
    id: 'op-1',
    full_name: 'Ravi Driver',
    email: 'ravi.operator@example.test',
    phone: '+91 90000 00001',
    license_number: null,
    status: 'available',
    suspended_reason: null,
    ambulance_id: 'amb-1',
    ambulance_number: 'AMB-101',
    active_assignment_id: null,
    ...overrides,
  }
}

export function makeOperatorProfile(overrides: Partial<OperatorProfile> = {}): OperatorProfile {
  return {
    id: 'op-1',
    full_name: 'Ravi Driver',
    email: 'ravi.operator@example.test',
    phone: null,
    license_number: null,
    status: 'offline',
    suspended_reason: null,
    hospital: { id: 'hospital-1', name: 'Sunrise Hospital', address_line: null, city: 'Pune' },
    ambulance: {
      id: 'amb-1',
      ambulance_number: 'AMB-101',
      ambulance_type: 'als',
      capabilities: ['oxygen'],
      status: 'available',
    },
    active_assignment_id: null,
    ...overrides,
  }
}

export function makeSummary(overrides: Partial<AssignmentSummary> = {}): AssignmentSummary {
  return {
    id: 'asg-1',
    status: 'pending_operator_acceptance',
    is_active: true,
    request_id: 'req-1',
    request_number: 'ER-261217-ABC234',
    ambulance_number: 'AMB-101',
    ambulance_type: 'als',
    hospital_name: 'Sunrise Hospital',
    assigned_at: NOW(),
    updated_at: NOW(),
    ...overrides,
  }
}

export function makeAssignment(overrides: Partial<AssignmentDetail> = {}): AssignmentDetail {
  return {
    id: 'asg-1',
    status: 'pending_operator_acceptance',
    is_active: true,
    viewer_role: 'ambulance_operator',
    request: { id: 'req-1', request_number: 'ER-261217-ABC234', request_type: 'icu_requirement', priority: 'high' },
    hospital: { id: 'hospital-1', name: 'Sunrise Hospital', address_line: '1 MG Road', city: 'Pune' },
    dispatching_hospital: { id: 'hospital-1', name: 'Sunrise Hospital', address_line: '1 MG Road', city: 'Pune' },
    destination_changed_at: null,
    can_request_destination_change: false,
    ambulance: {
      id: 'amb-1',
      ambulance_number: 'AMB-101',
      ambulance_type: 'als',
      capabilities: ['oxygen'],
      status: 'assigned',
    },
    operator: { full_name: 'Ravi Driver', phone: '+91 90000 00001' },
    pickup: { latitude: 18.5204, longitude: 73.8567, address: 'Near FC Road' },
    destination: { latitude: 18.53, longitude: 73.87 },
    patient_contact: { full_name: 'Asha Verma', contact_phone: '+91 98765 43210' },
    required_capabilities: ['oxygen'],
    dispatch_note: 'Gate 2',
    assigned_at: NOW(),
    respond_by: null,
    accepted_at: null,
    departed_at: null,
    arrived_at_pickup_at: null,
    pickup_confirmed_at: null,
    arrived_at: null,
    completed_at: null,
    rejected_at: null,
    rejection_reason: null,
    cancelled_at: null,
    cancellation_reason: null,
    tracking_allowed: false,
    last_location: null,
    gps_stale_after_seconds: 60,
    allowed_actions: ['accept', 'reject'],
    history: [
      {
        previous_status: null,
        new_status: 'pending_operator_acceptance',
        actor_role: 'hospital_admin',
        actor_label: 'Hospital',
        reason: null,
        created_at: NOW(),
      },
    ],
    version: 1,
    ...overrides,
  }
}

export function makeRoute(overrides: Partial<RouteInfo> = {}): RouteInfo {
  return {
    assignment_id: 'asg-1',
    phase: 'to_pickup',
    ambulance_position: null,
    pickup: { latitude: 18.5204, longitude: 73.8567 },
    destination: { latitude: 18.53, longitude: 73.87 },
    provider: null,
    available: false,
    geometry: [],
    legs: [{ from_label: 'Pickup', to_label: 'Hospital', straight_line_km: 1.8, road_distance_km: null, duration_minutes: null }],
    eta_minutes_to_pickup: null,
    eta_minutes_to_hospital: null,
    traffic_aware: false,
    calculated_at: NOW(),
    note: 'Road routing is unavailable. Distances are straight-line; no travel time estimate.',
    ...overrides,
  }
}

export function makeEligible(overrides: Partial<EligibleAmbulances> = {}): EligibleAmbulances {
  return {
    request_id: 'req-1',
    request_number: 'ER-261217-ABC234',
    required_capabilities: [],
    ambulance_type: null,
    gps_stale_after_seconds: 60,
    items: [
      {
        ambulance: { id: 'amb-1', ambulance_number: 'AMB-101', ambulance_type: 'als', capabilities: ['oxygen'], status: 'available' },
        operator: { id: 'op-1', full_name: 'Ravi Driver', status: 'available' },
        eligible: true,
        reasons: [],
        missing_capabilities: [],
        distance_km: 2.4,
        location_source: 'station',
        location_age_seconds: null,
      },
      {
        ambulance: { id: 'amb-2', ambulance_number: 'AMB-102', ambulance_type: 'bls', capabilities: [], status: 'out_of_service' },
        operator: null,
        eligible: false,
        reasons: ['Out of service.'],
        missing_capabilities: [],
        distance_km: null,
        location_source: null,
        location_age_seconds: null,
      },
    ],
    ...overrides,
  }
}
