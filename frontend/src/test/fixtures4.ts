/** Synthetic fixtures for Stage 4 (patient portal and emergency requests) tests. */
import type { EmergencyRequestDetail, HospitalRequestDetail } from '../types/emergency'
import type { HospitalDiscoveryItem } from '../types/hospital'
import type { PatientProfile } from '../types/patient'
import { makeHospital } from './fixtures'

export function makeProfile(overrides: Partial<PatientProfile> = {}): PatientProfile {
  return {
    id: 'patient-1',
    user_id: 'id-patient',
    full_name: 'Test patient',
    email: 'patient@example.com',
    phone: '+91 98765 43210',
    date_of_birth: null,
    sex: null,
    blood_group: null,
    address_line: null,
    city: null,
    state: null,
    postal_code: null,
    emergency_contact_name: null,
    emergency_contact_phone: null,
    medical_notes: null,
    default_location: null,
    completion: { percent: 17, missing: ['date_of_birth', 'city', 'emergency_contact_name', 'emergency_contact_phone', 'default_location'] },
    created_at: '2026-12-17T08:00:00Z',
    updated_at: '2026-12-17T08:00:00Z',
    ...overrides,
  }
}

export function makeDiscoveryHospital(overrides: Partial<HospitalDiscoveryItem> = {}): HospitalDiscoveryItem {
  const {
    registration_number: _r,
    email: _e,
    verification_notes: _v,
    rejection_reason: _j,
    submitted_at: _s,
    is_active: _a,
    created_at: _c,
    updated_at: _u,
    identity_editable: _i,
    profile_editable: _p,
    department_count: _d,
    specialist_count: _sc,
    resource_count: _rc,
    ...pub
  } = makeHospital()
  return {
    ...pub,
    distance_km: null,
    departments: ['Cardiology', 'Emergency Medicine'],
    specialist_count: 4,
    on_duty_specialist_count: 2,
    resource_summary: [
      {
        category: 'icu_beds',
        label: 'ICU beds',
        tracking_mode: 'count',
        resource_count: 1,
        total_quantity: 20,
        available_quantity: 2,
        operational_count: 0,
        verified_count: 0,
        oldest_update_at: new Date().toISOString(), // fresh now: badges age labels in real time
        freshness_status: 'fresh',
      },
    ],
    last_resource_update_at: '2026-12-17T08:00:00Z',
    ...overrides,
  }
}

export function makeRequestDetail(overrides: Partial<EmergencyRequestDetail> = {}): EmergencyRequestDetail {
  return {
    id: 'req-1',
    request_number: 'ER-261217-ABC234',
    request_type: 'icu_requirement',
    priority: 'high',
    status: 'pending_hospital_review',
    hospital: {
      id: 'hospital-1',
      name: 'Sunrise Hospital',
      city: 'Pune',
      address_line: '12 Example Road',
      phone: '+91 20 4000 1000',
      emergency_phone: '+91 20 4000 1111',
    },
    created_at: '2026-12-17T08:00:00Z',
    updated_at: '2026-12-17T08:00:00Z',
    expires_at: '2026-12-17T09:00:00Z',
    is_active: true,
    description: 'Breathing difficulty',
    symptoms_summary: null,
    additional_info: null,
    required_resources: ['icu_beds'],
    latitude: 18.5204,
    longitude: 73.8567,
    location_address: null,
    contact_phone: '+91 98765 43210',
    shares_medical_info: false,
    hospital_note: null,
    decline_reason: null,
    cancellation_reason: null,
    responded_at: null,
    closed_at: null,
    cancelled_at: null,
    allowed_actions: ['cancel'],
    ambulance: { requested_at: null, assignment_id: null, assignment_status: null },
    history: [
      { id: 1, previous_status: null, new_status: 'submitted', actor_role: 'patient', actor_label: 'You', change_reason: 'Request submitted by the patient.', created_at: '2026-12-17T08:00:00Z' },
      { id: 2, previous_status: 'submitted', new_status: 'pending_hospital_review', actor_role: 'patient', actor_label: 'You', change_reason: 'Sent to Sunrise Hospital.', created_at: '2026-12-17T08:00:00Z' },
    ],
    ...overrides,
  }
}

export function makeHospitalRequest(overrides: Partial<HospitalRequestDetail> = {}): HospitalRequestDetail {
  return {
    id: 'req-1',
    request_number: 'ER-261217-ABC234',
    request_type: 'icu_requirement',
    priority: 'critical',
    status: 'pending_hospital_review',
    patient_name: 'Asha Verma',
    required_resources: ['icu_beds'],
    distance_km: 3.4,
    created_at: '2026-12-17T08:00:00Z',
    updated_at: '2026-12-17T08:00:00Z',
    expires_at: '2026-12-17T09:00:00Z',
    description: 'Breathing difficulty',
    symptoms_summary: null,
    additional_info: null,
    patient: { full_name: 'Asha Verma', contact_phone: '+91 98765 43210' },
    latitude: 18.5204,
    longitude: 73.8567,
    location_address: 'Near the station',
    shared_medical_info: null,
    hospital_note: null,
    decline_reason: null,
    cancellation_reason: null,
    responded_at: null,
    closed_at: null,
    allowed_actions: ['accept', 'decline'],
    ambulance: { requested_at: null, assignment_id: null, assignment_status: null },
    history: [],
    ...overrides,
  }
}
