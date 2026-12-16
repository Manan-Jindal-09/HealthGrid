import axios, { AxiosError } from 'axios'

/** Base URL for every API call. Defaults to the Vite dev proxy at /api. */
export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL || '/api'

/**
 * Shared Axios instance. Feature services (auth, hospitals, ...) import this
 * instead of calling axios directly, so base URL, timeouts and (from Stage 2)
 * the JWT interceptor live in one place.
 */
export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 8000,
  withCredentials: true, // refresh-token cookie (Stage 2)
  headers: { Accept: 'application/json' },
})

/** Normalised error every UI component can render. */
export class ApiError extends Error {
  readonly status: number | null
  readonly code: string

  constructor(message: string, status: number | null, code: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

interface BackendErrorBody {
  error?: { code?: string; message?: string }
}

/** Converts any thrown value into an ApiError with a human-readable message. */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error

  if (axios.isAxiosError(error)) {
    const axiosError = error as AxiosError<BackendErrorBody>
    if (axiosError.code === AxiosError.ERR_CANCELED) {
      return new ApiError('Request was cancelled.', null, 'cancelled')
    }
    if (!axiosError.response) {
      const timedOut = axiosError.code === AxiosError.ECONNABORTED
      return new ApiError(
        timedOut
          ? 'The HealthGrid API did not respond in time.'
          : 'Cannot reach the HealthGrid API. Is the backend running?',
        null,
        timedOut ? 'timeout' : 'network_error',
      )
    }
    const { status, data } = axiosError.response
    return new ApiError(
      data?.error?.message ?? `The API returned HTTP ${status}.`,
      status,
      data?.error?.code ?? 'http_error',
    )
  }

  return new ApiError('An unexpected error occurred.', null, 'unknown')
}
