import type {
  EmergencyRequestCreate,
  EmergencyRequestDetail,
  EmergencyRequestSummary,
  EmergencyStatus,
  HospitalRequestDetail,
  HospitalRequestSummary,
} from '../types/emergency'
import type { Page } from '../types/hospital'
import { apiClient } from './api'
import { cleanParams, unwrap } from './request'

// ----- Patient -----

/**
 * The Idempotency-Key is generated once per form submission attempt: a double click or
 * a network retry sends the same key and the server returns the original request.
 */
export function createEmergencyRequest(
  payload: EmergencyRequestCreate,
  idempotencyKey: string,
): Promise<EmergencyRequestDetail> {
  return unwrap(
    apiClient.post<EmergencyRequestDetail>('/emergency-requests', payload, {
      headers: { 'Idempotency-Key': idempotencyKey },
    }),
  )
}

export function listMyRequests(
  params: { group?: 'active' | 'closed' | 'all'; status?: EmergencyStatus; page?: number; page_size?: number } = {},
): Promise<Page<EmergencyRequestSummary>> {
  return unwrap(apiClient.get<Page<EmergencyRequestSummary>>('/emergency-requests/me', { params: cleanParams(params) }))
}

export function getMyRequest(id: string): Promise<EmergencyRequestDetail> {
  return unwrap(apiClient.get<EmergencyRequestDetail>(`/emergency-requests/${id}`))
}

export function cancelMyRequest(id: string, reason?: string): Promise<EmergencyRequestDetail> {
  return unwrap(apiClient.post<EmergencyRequestDetail>(`/emergency-requests/${id}/cancel`, reason ? { reason } : {}))
}

export function selectHospitalForRequest(id: string, hospitalId: string): Promise<EmergencyRequestDetail> {
  return unwrap(
    apiClient.post<EmergencyRequestDetail>(`/emergency-requests/${id}/select-hospital`, { hospital_id: hospitalId }),
  )
}

// ----- Hospital -----

export function listHospitalRequests(
  params: { status?: EmergencyStatus; page?: number } = {},
): Promise<Page<HospitalRequestSummary>> {
  return unwrap(apiClient.get<Page<HospitalRequestSummary>>('/hospitals/me/requests', { params: cleanParams(params) }))
}

export function getHospitalRequest(id: string): Promise<HospitalRequestDetail> {
  return unwrap(apiClient.get<HospitalRequestDetail>(`/hospitals/me/requests/${id}`))
}

export function acceptRequest(id: string, note?: string): Promise<HospitalRequestDetail> {
  return unwrap(apiClient.post<HospitalRequestDetail>(`/hospitals/me/requests/${id}/accept`, note ? { note } : {}))
}

export function declineRequest(id: string, reason: string): Promise<HospitalRequestDetail> {
  return unwrap(apiClient.post<HospitalRequestDetail>(`/hospitals/me/requests/${id}/decline`, { reason }))
}

export function completeRequest(id: string, note?: string): Promise<HospitalRequestDetail> {
  return unwrap(apiClient.post<HospitalRequestDetail>(`/hospitals/me/requests/${id}/complete`, note ? { note } : {}))
}
