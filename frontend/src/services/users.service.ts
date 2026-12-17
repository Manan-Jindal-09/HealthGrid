import type { AuthUser, ProfileUpdatePayload } from '../types/auth'
import { apiClient, toApiError } from './api'

/** PATCH /api/users/me: only full_name and phone can change. */
export async function updateProfile(payload: ProfileUpdatePayload): Promise<AuthUser> {
  try {
    return (await apiClient.patch<AuthUser>('/users/me', payload)).data
  } catch (error) {
    throw toApiError(error)
  }
}
