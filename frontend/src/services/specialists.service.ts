import type { Page, Specialist, SpecialistFilters, SpecialistPayload } from '../types/hospital'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

export function listSpecialists(filters: SpecialistFilters = {}): Promise<Page<Specialist>> {
  return unwrap(
    apiClient.get<Page<Specialist>>('/hospitals/me/specialists', { params: cleanParams(filters) }),
  )
}

export function createSpecialist(payload: SpecialistPayload): Promise<Specialist> {
  return unwrap(apiClient.post<Specialist>('/hospitals/me/specialists', payload))
}

export function updateSpecialist(id: string, payload: SpecialistPayload): Promise<Specialist> {
  return unwrap(apiClient.patch<Specialist>(`/specialists/${id}`, payload))
}

export async function deleteSpecialist(id: string): Promise<void> {
  await unwrap(apiClient.delete(`/specialists/${id}`))
}
