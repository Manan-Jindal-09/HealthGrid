import type {
  DiscoveryFilters,
  HospitalDiscoveryItem,
  Page,
  PublicDepartment,
  PublicSpecialist,
} from '../types/hospital'
import type { DiscoveredDetail, LinkCandidate, NearbyQuery, NearbyResponse } from '../types/discovery'
import type { ResourcePublic } from '../types/resource'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

/** Public, approved hospitals only. Coordinates are rounded by the caller (privacy). */
export function searchHospitals(filters: DiscoveryFilters = {}): Promise<Page<HospitalDiscoveryItem>> {
  return unwrap(apiClient.get<Page<HospitalDiscoveryItem>>('/hospitals', { params: cleanParams(filters) }))
}

export function nearbyHospitals(lat: number, lng: number, radiusKm = 25, limit = 5): Promise<HospitalDiscoveryItem[]> {
  return unwrap(
    apiClient.get<HospitalDiscoveryItem[]>('/hospitals/nearby', {
      params: { lat, lng, radius_km: radiusKm, limit },
    }),
  )
}

export function getPublicHospital(id: string, location?: { lat: number; lng: number }): Promise<HospitalDiscoveryItem> {
  return unwrap(apiClient.get<HospitalDiscoveryItem>(`/hospitals/${id}`, { params: location ?? {} }))
}

export function getPublicDepartments(id: string): Promise<PublicDepartment[]> {
  return unwrap(apiClient.get<PublicDepartment[]>(`/hospitals/${id}/departments`))
}

export function getPublicSpecialists(id: string, page = 1): Promise<Page<PublicSpecialist>> {
  return unwrap(apiClient.get<Page<PublicSpecialist>>(`/hospitals/${id}/specialists`, { params: { page, page_size: 50 } }))
}

export function getPublicResources(id: string): Promise<ResourcePublic[]> {
  return unwrap(apiClient.get<ResourcePublic[]>(`/hospitals/${id}/resources`))
}

// ---------- Part 10: automatic discovery (partners + hospitals from public map data) ----------

/** Partners and discovered hospitals near a point. Coordinates are rounded by the caller. */
export function discoverNearby(query: NearbyQuery): Promise<NearbyResponse> {
  return unwrap(apiClient.get<NearbyResponse>('/discovery/hospitals/nearby', { params: cleanParams({ ...query }) }))
}

export function getDiscoveredHospital(
  id: string,
  location?: { latitude: number; longitude: number },
): Promise<DiscoveredDetail> {
  return unwrap(apiClient.get<DiscoveredDetail>(`/discovery/hospitals/${id}`, { params: location ?? {} }))
}

export function listLinkReviews(): Promise<LinkCandidate[]> {
  return unwrap(apiClient.get<LinkCandidate[]>('/discovery/link-reviews'))
}

export function decideLinkReview(id: string, decision: 'link' | 'keep_separate'): Promise<void> {
  return unwrap(apiClient.post<void>(`/discovery/link-reviews/${id}`, { decision }))
}

export function setDiscoveredDisputed(id: string, disputed: boolean): Promise<void> {
  return unwrap(apiClient.post<void>(`/discovery/hospitals/${id}/dispute`, { disputed }))
}
