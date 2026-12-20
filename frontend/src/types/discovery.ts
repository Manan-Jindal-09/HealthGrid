/**
 * Automatic hospital discovery (Part 10). Mirrors backend/app/modules/discovery/schemas.py.
 *
 * One list mixes HealthGrid verified partners and hospitals found in public map data
 * (OpenStreetMap). `discovery_status` is about HealthGrid participation; `data_quality`
 * is only how complete the external record is. They are never mixed.
 */
import type { CategoryAvailability } from './hospital'

export type DiscoveryStatus =
  | 'verified_partner'
  | 'registered_pending_verification'
  | 'discovered_unverified'
  | 'disputed'

export type ProviderState = 'fresh' | 'cached' | 'refreshing' | 'stale' | 'unavailable' | 'disabled'
export type DiscoverySort = 'distance' | 'suitability'
export type FacilityFilter = 'hospital' | 'clinic'

export const DISCOVERY_RADII = [5, 10, 25, 50] as const
export const DEFAULT_DISCOVERY_RADIUS = 25

export const DISCOVERY_STATUS_LABELS: Record<DiscoveryStatus, string> = {
  verified_partner: 'HealthGrid verified partner',
  registered_pending_verification: 'Registered with HealthGrid, verification pending',
  discovered_unverified: 'Not registered with HealthGrid',
  disputed: 'Record disputed',
}

export const SOURCE_LABELS: Record<string, string> = {
  openstreetmap: 'Discovered from OpenStreetMap',
  synthetic: 'Synthetic demo record',
  healthgrid: 'HealthGrid partner profile',
}

export interface SourceRef {
  source: string
  external_id: string | null
  last_seen_at: string | null
  url: string | null
}

export interface Suitability {
  score: number
  distance_score: number
  emergency_score: number
  mode_version: string
  explanation: string[]
}

export interface RouteInfo {
  status: 'available' | 'unavailable' | 'disabled'
  road_distance_km: number | null
  eta_minutes: number | null
  traffic_aware: boolean
  provider: string | null
}

export interface NearbyHospital {
  id: string
  kind: 'partner' | 'discovered'
  discovery_status: DiscoveryStatus
  name: string | null
  latitude: number
  longitude: number
  address: string | null
  city: string | null
  state: string | null
  postcode: string | null
  country: string | null
  phone: string | null
  website: string | null
  facility_type: string
  emergency: 'yes' | 'no' | 'unknown'
  specialties: string[]
  distance_km: number | null
  data_quality: number | null
  sources: SourceRef[]
  last_updated_at: string | null
  resources_known: boolean
  resource_summary: CategoryAvailability[]
  can_receive_requests: boolean
  possible_duplicate_of: string | null
  partner_hospital_id: string | null
  is_simulated: boolean
  route: RouteInfo | null
  suitability: Suitability | null
}

export interface ProviderStatus {
  source: string
  status: ProviderState
  refreshed_at: string | null
  message: string
  attribution: string
}

export interface NearbyResponse {
  items: NearbyHospital[]
  total: number
  radius_km: number
  sort: DiscoverySort
  provider: ProviderStatus
  counts: Partial<Record<DiscoveryStatus, number>>
  routing_enabled: boolean
}

export interface DiscoveredDetail extends NearbyHospital {
  operator_type: string | null
  first_discovered_at: string | null
  source_updated_at: string | null
  external_tags: Record<string, string>
  attribution: string
}

export interface NearbyQuery {
  latitude: number
  longitude: number
  radius_km: number
  q?: string
  facility_type?: FacilityFilter
  emergency_only?: boolean
  sort?: DiscoverySort
}

export interface LinkCandidate {
  id: string
  external_id: string
  source: string
  name: string | null
  address: string | null
  city: string | null
  latitude: number
  longitude: number
  candidate_hospital_id: string
  candidate_hospital_name: string
  candidate_status: string
  distance_m: number
  is_simulated: boolean
}

export function hospitalDisplayName(hospital: { name: string | null }): string {
  return hospital.name ?? 'Name not recorded in the source'
}
