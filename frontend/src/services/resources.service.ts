import type { Page } from '../types/hospital'
import type {
  AvailabilityPayload,
  CatalogueEntry,
  HistoryFilters,
  Resource,
  ResourceCreatePayload,
  ResourceDetailsPayload,
  ResourceHistoryEntry,
  ResourceSummary,
} from '../types/resource'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

export function getCatalogue(): Promise<CatalogueEntry[]> {
  return unwrap(apiClient.get<CatalogueEntry[]>('/resources/catalogue'))
}

export function listMyResources(): Promise<Resource[]> {
  return unwrap(apiClient.get<Resource[]>('/hospitals/me/resources'))
}

export function createResource(payload: ResourceCreatePayload): Promise<Resource> {
  return unwrap(apiClient.post<Resource>('/hospitals/me/resources', payload))
}

/** Locks the row server-side and fails with 409 resource_version_conflict if stale. */
export function updateAvailability(id: string, payload: AvailabilityPayload): Promise<Resource> {
  return unwrap(apiClient.post<Resource>(`/resources/${id}/update-availability`, payload))
}

export function updateResourceDetails(id: string, payload: ResourceDetailsPayload): Promise<Resource> {
  return unwrap(apiClient.patch<Resource>(`/resources/${id}`, payload))
}

export function requestVerification(id: string, version: number, note?: string): Promise<Resource> {
  return unwrap(
    apiClient.post<Resource>(`/resources/${id}/request-verification`, note ? { version, note } : { version }),
  )
}

export function getResourceSummary(): Promise<ResourceSummary> {
  return unwrap(apiClient.get<ResourceSummary>('/hospitals/me/resources/summary'))
}

export function getResourceHistory(filters: HistoryFilters = {}): Promise<Page<ResourceHistoryEntry>> {
  return unwrap(
    apiClient.get<Page<ResourceHistoryEntry>>('/hospitals/me/resources/history', {
      params: cleanParams(filters),
    }),
  )
}
