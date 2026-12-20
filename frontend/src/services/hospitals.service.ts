import type {
  HospitalPrivate,
  HospitalRegisterPayload,
  HospitalRegistrationResponse,
  HospitalUpdatePayload,
  HospitalVerificationOverview,
} from '../types/hospital'
import { apiClient } from './api'
import { unwrap } from './request'

/** POST /api/auth/register/hospital: new hospital (pending) + its first administrator. */
export function registerHospital(payload: HospitalRegisterPayload): Promise<HospitalRegistrationResponse> {
  return unwrap(
    apiClient.post<HospitalRegistrationResponse>('/auth/register/hospital', payload, {
      skipAuthRefresh: true,
    }),
  )
}

export function getMyHospital(): Promise<HospitalPrivate> {
  return unwrap(apiClient.get<HospitalPrivate>('/hospitals/me'))
}

export function updateMyHospital(payload: HospitalUpdatePayload): Promise<HospitalPrivate> {
  return unwrap(apiClient.patch<HospitalPrivate>('/hospitals/me', payload))
}

export function resubmitMyHospital(note: string | null): Promise<HospitalPrivate> {
  return unwrap(apiClient.post<HospitalPrivate>('/hospitals/me/resubmit', note ? { note } : {}))
}

export function getMyVerification(): Promise<HospitalVerificationOverview> {
  return unwrap(apiClient.get<HospitalVerificationOverview>('/hospitals/me/verification'))
}
