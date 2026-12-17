import type {
  DiscoveryFilters,
  HospitalDiscoveryItem,
  Page,
  PublicDepartment,
  PublicSpecialist,
} from '../types/hospital'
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
