/** Mirrors backend/app/modules/matching/schemas.py (Stage 6). */
import type { EmergencyStatus } from './emergency'
import type { HospitalType, OwnershipType } from './hospital'
import type {
  FreshnessStatus,
  OperationalStatus,
  ResourceCategory,
  ResourceType,
  ResourceVerificationStatus,
  TrackingMode,
} from './resource'

export type Dimension =
  | 'resource_availability'
  | 'distance'
  | 'freshness'
  | 'verification'
  | 'department_suitability'
  | 'emergency_capability'

export type RequirementState = 'confirmed' | 'provisional' | 'unavailable' | 'missing'

export interface MatchingRequest {
  emergency_request_id: string
  max_radius_km?: number
  hospital_types?: HospitalType[]
  ownership_types?: OwnershipType[]
  department?: string
  specialization?: string
  resource_types?: string[]
  emergency_services_only?: boolean
  limit?: number
}

export interface MatchedHospital {
  id: string
  name: string
  hospital_type: HospitalType
  ownership_type: OwnershipType
  city: string
  address_line: string
  latitude: number
  longitude: number
  emergency_services_available: boolean
  verification_status: 'approved'
}

export interface ScoreDimension {
  key: Dimension
  label: string
  score: number | null
  weight: number
  effective_weight: number
}

export interface RequirementMatch {
  key: string
  label: string
  category: ResourceCategory
  state: RequirementState
  resource_id: string | null
  resource_name: string | null
  resource_type: ResourceType | null
  tracking_mode: TrackingMode | null
  available_quantity: number | null
  total_quantity: number | null
  unit: string | null
  operational_status: OperationalStatus | null
  verification_status: ResourceVerificationStatus | null
  freshness_status: FreshnessStatus | null
  last_updated_at: string | null
  version: number | null
}

export interface DepartmentMatch {
  requested_department: string | null
  matched_department: string | null
  requested_specialization: string | null
  specialists_on_duty: number
  specialists_on_call: number
}

export interface Recommendation {
  rank: number
  eligibility_status: 'eligible' | 'provisional'
  hospital: MatchedHospital
  overall_score: number
  distance: { distance_km: number | null; source: 'postgis' | null; straight_line: boolean }
  eta: { duration_minutes: number; route_distance_km: number; source: 'osrm'; traffic_aware: boolean } | null
  score_breakdown: ScoreDimension[]
  requirements: RequirementMatch[]
  department_match: DepartmentMatch | null
  matching_reasons: string[]
  warnings: string[]
}

export interface ExcludedHospital {
  hospital_id: string
  name: string
  city: string
  distance_km: number | null
  reason_codes: string[]
  reasons: string[]
}

export interface MatchingCriteria {
  requirements: {
    key: string
    label: string
    category: ResourceCategory
    resource_types: ResourceType[]
    source: 'request_type' | 'patient_selected' | 'criteria'
  }[]
  radius_km: number
  hospital_types: HospitalType[]
  ownership_types: OwnershipType[]
  department: string | null
  specialization: string | null
  emergency_services_only: boolean
  limit: number
}

export interface MatchingResult {
  recommendation_id: string
  emergency_request_id: string
  request_number: string
  request_status: EmergencyStatus
  selectable: boolean
  generated_at: string
  algorithm_version: string
  /** Algorithm version + hash of the weights in force (Stage 9); absent on older results. */
  config_version?: string | null
  location_source: 'emergency_request'
  criteria: MatchingCriteria
  results: Recommendation[]
  provisional_results: Recommendation[]
  excluded_hospitals: ExcludedHospital[]
  eligible_count: number
  provisional_count: number
  excluded_count: number
  candidates_considered: number
  routing: { provider: 'osrm' | null; available: boolean; note: string }
  limitations: string[]
  /** Part 10: nearby hospitals that are not on HealthGrid (unscored). Absent in older runs. */
  nearby_not_on_healthgrid?: UnregisteredNearby[]
  discovery?: { status: string; refreshed_at: string | null; message: string; attribution: string } | null
}

export interface UnregisteredNearby {
  discovered_id: string
  name: string | null
  city: string | null
  address: string | null
  latitude: number
  longitude: number
  distance_km: number | null
  emergency: 'yes' | 'no' | 'unknown'
  discovery_status: string
  source: string
  external_id: string
  is_simulated: boolean
}
