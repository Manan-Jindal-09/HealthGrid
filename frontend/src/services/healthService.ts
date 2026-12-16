import type { HealthResponse } from '../types/health'
import { apiClient, toApiError } from './apiClient'

/**
 * Calls GET /api/health.
 *
 * The backend answers 200 when every dependency is up and 503 when one is
 * down. Both carry a full HealthResponse body, so both are treated as a
 * successful *answer*; only network failures and other statuses throw.
 */
export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  try {
    const response = await apiClient.get<HealthResponse>('/health', {
      signal,
      validateStatus: (status) => status === 200 || status === 503,
    })
    return response.data
  } catch (error) {
    throw toApiError(error)
  }
}
