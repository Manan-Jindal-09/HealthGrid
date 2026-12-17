/**
 * Types mirroring the backend hospital, department, specialist and verification schemas
 * (backend/app/modules/{hospitals,departments,specialists,verification}/schemas.py).
 */
import type { AuthUser, UserRole } from './auth'
import type { FreshnessStatus, ResourceCategory, TrackingMode } from './resource'

/** Every paginated list endpoint returns this envelope. */
export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export type HospitalType =
  | 'general_hospital'
  | 'multispecialty_hospital'
  | 'super_specialty_hospital'
  | 'clinic'
  | 'medical_college_hospital'
  | 'government_hospital'
  | 'other'

export type OwnershipType = 'government' | 'private' | 'trust' | 'other'

export type HospitalVerificationStatus =
  | 'pending'
  | 'under_review'
  | 'approved'
  | 'rejected'
  | 'changes_requested'

export type HospitalReviewAction =
  | 'submitted'
  | 'review_started'
  | 'approved'
  | 'rejected'
  | 'changes_requested'
  | 'resubmitted'

export type HospitalReviewDecision = 'start_review' | 'approve' | 'reject' | 'request_changes'

export type SpecialistAvailability = 'on_duty' | 'on_call' | 'off_duty'

export const HOSPITAL_TYPE_LABELS: Record<HospitalType, string> = {
  general_hospital: 'General hospital',
  multispecialty_hospital: 'Multispecialty hospital',
  super_specialty_hospital: 'Super specialty hospital',
  clinic: 'Clinic',
  medical_college_hospital: 'Medical college hospital',
  government_hospital: 'Government hospital',
  other: 'Other',
}

export const OWNERSHIP_LABELS: Record<OwnershipType, string> = {
  government: 'Government',
  private: 'Private',
  trust: 'Trust',
  other: 'Other',
}

export const HOSPITAL_STATUS_LABELS: Record<HospitalVerificationStatus, string> = {
  pending: 'Pending verification',
  under_review: 'Under review',
  approved: 'Approved',
  rejected: 'Rejected',
  changes_requested: 'Changes requested',
}

export const REVIEW_ACTION_LABELS: Record<HospitalReviewAction, string> = {
  submitted: 'Registration submitted',
  review_started: 'Review started',
  approved: 'Approved',
  rejected: 'Rejected',
  changes_requested: 'Changes requested',
  resubmitted: 'Resubmitted after changes',
}

export const AVAILABILITY_LABELS: Record<SpecialistAvailability, string> = {
  on_duty: 'On duty',
  on_call: 'On call',
  off_duty: 'Off duty',
}

export interface HospitalPublic {
  id: string
  name: string
  hospital_type: HospitalType
  ownership_type: OwnershipType
  description: string | null
  phone: string
  emergency_phone: string | null
  website: string | null
  address_line: string
  city: string
  state: string
  postal_code: string
  country: string
  latitude: number
  longitude: number
  open_24_hours: boolean
  operating_hours: string | null
  emergency_services_available: boolean
  verification_status: HospitalVerificationStatus
  verified_at: string | null
  is_simulated: boolean
}

export interface HospitalPrivate extends HospitalPublic {
  registration_number: string
  email: string
  verification_notes: string | null
  rejection_reason: string | null
  submitted_at: string
  is_active: boolean
  created_at: string
  updated_at: string
  identity_editable: boolean
  profile_editable: boolean
  department_count: number
  specialist_count: number
  resource_count: number
}

/** Editable hospital details (registration form and profile form). */
export interface HospitalDetailsInput {
  name: string
  registration_number: string
  hospital_type: HospitalType
  ownership_type: OwnershipType
  description: string | null
  email: string
  phone: string
  emergency_phone: string | null
  website: string | null
  address_line: string
  city: string
  state: string
  postal_code: string
  country: string
  latitude: number
  longitude: number
  open_24_hours: boolean
  operating_hours: string | null
  emergency_services_available: boolean
}

export interface HospitalRegisterPayload {
  hospital: HospitalDetailsInput
  admin: {
    full_name: string
    email: string
    phone: string | null
    password: string
    password_confirm: string
  }
  accept_terms: boolean
  authorized_representative: boolean
}

export interface HospitalRegistrationResponse {
  message: string
  hospital: HospitalPrivate
  admin: AuthUser
}

export type HospitalUpdatePayload = Partial<Omit<HospitalDetailsInput, 'registration_number'>>

export interface HospitalReviewEntry {
  id: number
  action: HospitalReviewAction
  previous_status: HospitalVerificationStatus | null
  new_status: HospitalVerificationStatus
  review_notes: string | null
  rejection_reason: string | null
  actor_role: UserRole
  actor_name: string | null
  created_at: string
}

export interface HospitalVerificationOverview {
  hospital: HospitalPrivate
  history: HospitalReviewEntry[]
  next_step: string
}

export interface Department {
  id: string
  hospital_id: string
  name: string
  description: string | null
  floor_or_location: string | null
  is_active: boolean
  active_specialist_count: number
  specialist_count: number
  created_at: string
  updated_at: string
}

export interface DepartmentPayload {
  name?: string
  description?: string | null
  floor_or_location?: string | null
  is_active?: boolean
}

export interface Specialist {
  id: string
  hospital_id: string
  department_id: string
  department_name: string
  department_is_active: boolean
  full_name: string
  specialization: string
  qualification: string
  experience_years: number
  consultation_fee: string | null
  phone: string | null
  availability_status: SpecialistAvailability
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface SpecialistPayload {
  department_id?: string
  full_name?: string
  specialization?: string
  qualification?: string
  experience_years?: number
  consultation_fee?: string | null
  phone?: string | null
  availability_status?: SpecialistAvailability
  is_active?: boolean
}

export interface SpecialistFilters {
  department_id?: string
  availability_status?: SpecialistAvailability
  q?: string
  page?: number
  page_size?: number
}

// ----- Verification staff -----

export interface VerificationHospitalItem {
  id: string
  name: string
  registration_number: string
  hospital_type: HospitalType
  ownership_type: OwnershipType
  city: string
  state: string
  verification_status: HospitalVerificationStatus
  submitted_at: string
  verified_at: string | null
  is_simulated: boolean
}

export interface AdminContact {
  id: string
  full_name: string
  email: string
  phone: string | null
  is_active: boolean
  created_at: string
}

export interface VerificationHospitalDetail extends HospitalPrivate {
  administrators: AdminContact[]
  allowed_actions: HospitalReviewDecision[]
}

export interface HospitalReviewPayload {
  action: HospitalReviewDecision
  notes?: string
  rejection_reason?: string
}

// ----- Patient discovery (Stage 4) -----

export interface CategoryAvailability {
  category: ResourceCategory
  label: string
  tracking_mode: TrackingMode
  resource_count: number
  total_quantity: number
  available_quantity: number
  operational_count: number
  verified_count: number
  oldest_update_at: string | null
  freshness_status: FreshnessStatus
}

export interface HospitalDiscoveryItem extends HospitalPublic {
  distance_km: number | null
  departments: string[]
  specialist_count: number
  on_duty_specialist_count: number
  resource_summary: CategoryAvailability[]
  last_resource_update_at: string | null
}

export interface DiscoveryFilters {
  q?: string
  hospital_type?: HospitalType
  ownership_type?: OwnershipType
  emergency_services?: boolean
  department?: string
  specialization?: string
  resource_category?: ResourceCategory
  verified_resources?: boolean
  lat?: number
  lng?: number
  radius_km?: number
  page?: number
  page_size?: number
}

export interface PublicDepartment {
  id: string
  name: string
  description: string | null
  floor_or_location: string | null
  specialist_count: number
}

export interface PublicSpecialist {
  id: string
  department_id: string
  department_name: string
  full_name: string
  specialization: string
  qualification: string
  experience_years: number
  consultation_fee: string | null
  availability_status: SpecialistAvailability
}
