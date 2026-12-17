/** Types mirroring backend/app/modules/resources/schemas.py and the verification schemas. */
import type { UserRole } from './auth'
import type { HospitalVerificationStatus } from './hospital'

export type ResourceCategory =
  | 'general_beds'
  | 'icu_beds'
  | 'ventilators'
  | 'oxygen_support'
  | 'diagnostic_equipment'
  | 'emergency_facilities'
  | 'other'

export type ResourceType =
  | 'general_bed'
  | 'isolation_bed'
  | 'icu_bed'
  | 'nicu_bed'
  | 'ventilator'
  | 'oxygen_bed'
  | 'oxygen_cylinder'
  | 'oxygen_concentrator'
  | 'ct_scanner'
  | 'mri_scanner'
  | 'x_ray'
  | 'ultrasound'
  | 'emergency_department'
  | 'trauma_care'
  | 'cath_lab'
  | 'blood_bank'
  | 'ambulance_service'
  | 'other_equipment'

export type TrackingMode = 'count' | 'status'
export type OperationalStatus = 'operational' | 'limited' | 'unavailable'
export type ResourceVerificationStatus =
  | 'hospital_reported'
  | 'pending_verification'
  | 'verified'
  | 'disputed'
export type FreshnessStatus = 'fresh' | 'aging' | 'stale' | 'unknown'
export type ResourceDataSource = 'hospital_admin' | 'verification_staff' | 'external_integration'
export type ResourceChangeType =
  | 'created'
  | 'availability_updated'
  | 'details_updated'
  | 'deactivated'
  | 'reactivated'
export type ResourceVerificationAction = 'requested' | 'verified' | 'disputed' | 'reset'
export type ResourceDecision = 'verify' | 'dispute'

export const CATEGORY_LABELS: Record<ResourceCategory, string> = {
  general_beds: 'General beds',
  icu_beds: 'ICU beds',
  ventilators: 'Ventilators',
  oxygen_support: 'Oxygen support',
  diagnostic_equipment: 'Diagnostic equipment',
  emergency_facilities: 'Emergency facilities',
  other: 'Other equipment',
}

export const OPERATIONAL_LABELS: Record<OperationalStatus, string> = {
  operational: 'Operational',
  limited: 'Limited',
  unavailable: 'Unavailable',
}

export const RESOURCE_VERIFICATION_LABELS: Record<ResourceVerificationStatus, string> = {
  hospital_reported: 'Hospital reported',
  pending_verification: 'Pending verification',
  verified: 'Verified',
  disputed: 'Disputed',
}

export const FRESHNESS_LABELS: Record<FreshnessStatus, string> = {
  fresh: 'Fresh',
  aging: 'Aging',
  stale: 'Stale',
  unknown: 'Unknown',
}

export const CHANGE_TYPE_LABELS: Record<ResourceChangeType, string> = {
  created: 'Added',
  availability_updated: 'Availability updated',
  details_updated: 'Details edited',
  deactivated: 'Deactivated',
  reactivated: 'Reactivated',
}

export interface CatalogueEntry {
  resource_type: ResourceType
  category: ResourceCategory
  category_label: string
  label: string
  unit: string
  tracking_mode: TrackingMode
  description: string
  requires_custom_name: boolean
}

export interface Resource {
  id: string
  hospital_id: string
  resource_type: ResourceType
  category: ResourceCategory
  tracking_mode: TrackingMode
  resource_name: string
  description: string | null
  unit: string
  total_quantity: number
  occupied_quantity: number
  reserved_quantity: number
  out_of_service_quantity: number
  available_quantity: number
  operational_status: OperationalStatus | null
  verification_status: ResourceVerificationStatus
  freshness_status: FreshnessStatus
  verification_feedback: string | null
  data_source: ResourceDataSource
  last_updated_at: string | null
  last_updated_by_name: string | null
  last_verified_at: string | null
  version: number
  is_active: boolean
  is_simulated: boolean
  created_at: string
  updated_at: string
}

export interface Quantities {
  total_quantity?: number
  occupied_quantity?: number
  reserved_quantity?: number
  out_of_service_quantity?: number
  operational_status?: OperationalStatus
}

export interface ResourceCreatePayload extends Quantities {
  resource_type: ResourceType
  resource_name?: string
  description?: string | null
  unit?: string
  change_reason?: string
}

export interface AvailabilityPayload extends Quantities {
  version: number
  change_reason: string
}

export interface ResourceDetailsPayload {
  version: number
  change_reason: string
  resource_name?: string
  description?: string | null
  unit?: string
  is_active?: boolean
}

export interface ResourceHistoryEntry {
  id: number
  resource_id: string
  resource_name: string
  resource_type: ResourceType
  change_type: ResourceChangeType
  change_source: ResourceDataSource
  changed_by_id: string | null
  changed_by_name: string | null
  previous_total: number | null
  new_total: number
  previous_occupied: number | null
  new_occupied: number
  previous_reserved: number | null
  new_reserved: number
  previous_out_of_service: number | null
  new_out_of_service: number
  previous_available: number | null
  new_available: number
  previous_operational_status: OperationalStatus | null
  new_operational_status: OperationalStatus | null
  change_reason: string
  resource_version: number
  created_at: string
}

export interface HistoryFilters {
  resource_id?: string
  change_type?: ResourceChangeType
  from?: string
  to?: string
  page?: number
  page_size?: number
}

export interface CategorySummary {
  category: ResourceCategory
  label: string
  tracking_mode: TrackingMode
  resource_count: number
  total_quantity: number
  available_quantity: number
  operational_count: number
}

export interface ResourceSummary {
  hospital_id: string
  active_resource_count: number
  inactive_resource_count: number
  categories: CategorySummary[]
  freshness_counts: Record<FreshnessStatus, number>
  verification_counts: Record<ResourceVerificationStatus, number>
  needs_update: {
    id: string
    resource_name: string
    resource_type: ResourceType
    freshness_status: FreshnessStatus
    last_updated_at: string | null
  }[]
  last_resource_update_at: string | null
  recent_changes: ResourceHistoryEntry[]
  fresh_within_minutes: number
  stale_after_minutes: number
}

// ----- Verification staff -----

export interface ResourceQueueItem {
  hospital_id: string
  hospital_name: string
  hospital_city: string
  resource: Resource
}

export interface ResourceReviewEntry {
  id: number
  action: ResourceVerificationAction
  previous_status: ResourceVerificationStatus
  new_status: ResourceVerificationStatus
  notes: string | null
  reason: string | null
  actor_role: UserRole
  actor_name: string
  resource_version: number
  total_quantity: number
  available_quantity: number
  operational_status: OperationalStatus | null
  created_at: string
}

export interface ResourceReviewDetail {
  hospital_id: string
  hospital_name: string
  hospital_city: string
  hospital_verification_status: HospitalVerificationStatus
  resource: Resource
  reviews: ResourceReviewEntry[]
  allowed_decisions: ResourceDecision[]
}

export interface ResourceReviewPayload {
  decision: ResourceDecision
  version: number
  notes?: string
  reason?: string
}

/** GET /api/hospitals/{id}/resources: public view (no reserved/out-of-service split). */
export interface ResourcePublic {
  id: string
  hospital_id: string
  resource_type: ResourceType
  category: ResourceCategory
  tracking_mode: TrackingMode
  resource_name: string
  description: string | null
  unit: string
  total_quantity: number | null
  occupied_quantity: number | null
  available_quantity: number | null
  operational_status: OperationalStatus | null
  verification_status: ResourceVerificationStatus
  freshness_status: FreshnessStatus
  last_updated_at: string | null
  last_verified_at: string | null
  is_simulated: boolean
}
