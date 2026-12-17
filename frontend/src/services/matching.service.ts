import type { MatchingRequest, MatchingResult } from '../types/matching'
import { apiClient, toApiError } from './api'
import { unwrap } from './request'

/** Runs the matching engine for one of the patient's own requests (stored as a snapshot). */
export function runMatching(payload: MatchingRequest): Promise<MatchingResult> {
  return unwrap(apiClient.post<MatchingResult>('/matching/recommendations', payload))
}

export function getRecommendation(id: string): Promise<MatchingResult> {
  return unwrap(apiClient.get<MatchingResult>(`/matching/recommendations/${id}`))
}

/** The latest stored run for a request, or null when none has been generated yet. */
export async function getLatestRecommendation(requestId: string): Promise<MatchingResult | null> {
  try {
    return await unwrap(apiClient.get<MatchingResult>(`/matching/requests/${requestId}`))
  } catch (caught) {
    const error = toApiError(caught)
    if (error.status === 404 && error.code === 'no_matching_run') return null
    throw error
  }
}
