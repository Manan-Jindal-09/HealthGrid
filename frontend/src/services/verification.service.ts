import type {
  HospitalReviewEntry,
  HospitalReviewPayload,
  HospitalVerificationStatus,
  Page,
  VerificationHospitalDetail,
  VerificationHospitalItem,
} from '../types/hospital'
import type {
  ResourceQueueItem,
  ResourceReviewDetail,
  ResourceReviewPayload,
  ResourceVerificationStatus,
} from '../types/resource'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

export function listHospitalQueue(
  params: { status?: HospitalVerificationStatus[]; q?: string; page?: number } = {},
): Promise<Page<VerificationHospitalItem>> {
  const { status, ...rest } = params
  const search = new URLSearchParams(cleanParams(rest) as Record<string, string>)
  for (const value of status ?? []) search.append('status', value)
  return unwrap(apiClient.get<Page<VerificationHospitalItem>>(`/verification/hospitals?${search}`))
}

export function getHospitalForReview(id: string): Promise<VerificationHospitalDetail> {
  return unwrap(apiClient.get<VerificationHospitalDetail>(`/verification/hospitals/${id}`))
}

export function reviewHospital(id: string, payload: HospitalReviewPayload): Promise<VerificationHospitalDetail> {
  return unwrap(apiClient.post<VerificationHospitalDetail>(`/verification/hospitals/${id}/review`, payload))
}

export function getHospitalReviewHistory(id: string): Promise<HospitalReviewEntry[]> {
  return unwrap(apiClient.get<HospitalReviewEntry[]>(`/verification/hospitals/${id}/history`))
}

export function listResourceQueue(
  params: { status?: ResourceVerificationStatus; page?: number } = {},
): Promise<Page<ResourceQueueItem>> {
  return unwrap(apiClient.get<Page<ResourceQueueItem>>('/verification/resources', { params: cleanParams(params) }))
}

export function getResourceForReview(id: string): Promise<ResourceReviewDetail> {
  return unwrap(apiClient.get<ResourceReviewDetail>(`/verification/resources/${id}`))
}

export function reviewResource(id: string, payload: ResourceReviewPayload): Promise<ResourceReviewDetail> {
  return unwrap(apiClient.post<ResourceReviewDetail>(`/verification/resources/${id}/review`, payload))
}
