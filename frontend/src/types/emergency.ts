/** Mirrors backend/app/modules/emergencies/schemas.py. */
import type { UserRole } from './auth'
import type { BloodGroup, PatientSex } from './patient'
import type { ResourceCategory } from './resource'

export type EmergencyRequestType =
  | 'general_emergency'
  | 'icu_requirement'
  | 'hospital_admission'
  | 'oxygen_support'
  | 'ventilator_support'
  | 'diagnostic_assistance'
  | 'other'
export type EmergencyPriority = 'critical' | 'high' | 'medium' | 'low'
export type EmergencyStatus =
  | 'submitted'
  | 'pending_hospital_review'
  | 'accepted'
  | 'declined'
  | 'cancelled'
  | 'completed'
  | 'expired'

export const EMERGENCY_NOTICE =
  'For life-threatening emergencies, contact your local emergency services immediately. HealthGrid does not replace emergency medical care.'

export const REQUEST_TYPE_LABELS: Record<EmergencyRequestType, string> = {
  general_emergency: 'General emergency',
  icu_requirement: 'ICU requirement',
  hospital_admission: 'Hospital admission',
  oxygen_support: 'Oxygen support',
  ventilator_support: 'Ventilator support',
  diagnostic_assistance: 'Diagnostic assistance',
  other: 'Other medical assistance',
}

export const PRIORITY_LABELS: Record<EmergencyPriority, string> = {
  critical: 'Critical',
  high: 'High',
  medium: 'Medium',
  low: 'Low',
}

/** Submitted is never "accepted": each status says exactly what happened. */
export const STATUS_LABELS: Record<EmergencyStatus, string> = {
  submitted: 'Submitted · no hospital selected',
  pending_hospital_review: 'Waiting for hospital review',
  accepted: 'Accepted by hospital',
  declined: 'Declined by hospital',
  cancelled: 'Cancelled',
  completed: 'Completed',
  expired: 'Expired · no response',
}

export const ACTIVE_STATUSES: EmergencyStatus[] = ['submitted', 'pending_hospital_review', 'accepted']

export interface HospitalRef {
  id: string
  name: string
  city: string
  address_line: string
  phone: string
  emergency_phone: string | null
}

export interface StatusHistoryEntry {
  id: number
  previous_status: EmergencyStatus | null
  new_status: EmergencyStatus
  actor_role: UserRole | null
  actor_label: string
  change_reason: string | null
  created_at: string
}

export interface EmergencyRequestSummary {
  id: string
  request_number: string
  request_type: EmergencyRequestType
  priority: EmergencyPriority
  status: EmergencyStatus
  hospital: HospitalRef | null
  created_at: string
  updated_at: string
  expires_at: string | null
  is_active: boolean
}

/** Stage 7: ambulance state of a request (the trip has its own page). */
export interface RequestAmbulanceInfo {
  requested_at: string | null
  assignment_id: string | null
  assignment_status: string | null
}

export interface EmergencyRequestDetail extends EmergencyRequestSummary {
  description: string | null
  symptoms_summary: string | null
  additional_info: string | null
  required_resources: ResourceCategory[]
  latitude: number
  longitude: number
  location_address: string | null
  contact_phone: string
  shares_medical_info: boolean
  hospital_note: string | null
  decline_reason: string | null
  cancellation_reason: string | null
  responded_at: string | null
  closed_at: string | null
  cancelled_at: string | null
  allowed_actions: ('cancel' | 'select_hospital')[]
  ambulance: RequestAmbulanceInfo
  history: StatusHistoryEntry[]
}

export interface EmergencyRequestCreate {
  request_type: EmergencyRequestType
  priority: EmergencyPriority
  description: string | null
  symptoms_summary: string | null
  additional_info: string | null
  required_resources: ResourceCategory[]
  location: { latitude: number; longitude: number }
  location_address: string | null
  contact_phone: string
  hospital_id: string | null
  share_medical_info: boolean
}

export interface HospitalRequestSummary {
  id: string
  request_number: string
  request_type: EmergencyRequestType
  priority: EmergencyPriority
  status: EmergencyStatus
  patient_name: string
  required_resources: ResourceCategory[]
  distance_km: number
  created_at: string
  updated_at: string
  expires_at: string | null
}

export interface HospitalRequestDetail extends HospitalRequestSummary {
  description: string | null
  symptoms_summary: string | null
  additional_info: string | null
  patient: { full_name: string; contact_phone: string }
  latitude: number
  longitude: number
  location_address: string | null
  shared_medical_info: {
    age_years: number | null
    sex: PatientSex | null
    blood_group: BloodGroup | null
    medical_notes: string | null
  } | null
  hospital_note: string | null
  decline_reason: string | null
  cancellation_reason: string | null
  responded_at: string | null
  closed_at: string | null
  allowed_actions: ('accept' | 'decline' | 'complete')[]
  ambulance: RequestAmbulanceInfo
  history: StatusHistoryEntry[]
}
