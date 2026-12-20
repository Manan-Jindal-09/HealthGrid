import type { PatientProfile, PatientProfileUpdate } from '../types/patient'
import { apiClient } from './api'
import { unwrap } from './request'

export function getMyProfile(): Promise<PatientProfile> {
  return unwrap(apiClient.get<PatientProfile>('/patients/me'))
}

export function updateMyProfile(payload: PatientProfileUpdate): Promise<PatientProfile> {
  return unwrap(apiClient.patch<PatientProfile>('/patients/me', payload))
}
