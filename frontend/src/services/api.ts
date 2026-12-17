import axios, { AxiosError, type AxiosResponse } from 'axios'
import type { TokenResponse } from '../types/auth'

/** Base URL for every API call. Defaults to the Vite dev proxy at /api. */
export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL || '/api'

declare module 'axios' {
  interface AxiosRequestConfig {
    /** Never try to refresh the access token when this request returns 401. */
    skipAuthRefresh?: boolean
    /** Internal flag: this request is already the retry after a token refresh. */
    authRetried?: boolean
  }
}

/**
 * Shared Axios instance. Feature services (auth, users, hospitals, ...) import
 * this instead of calling axios directly, so the base URL, timeouts, the
 * Authorization header and token refresh live in one place.
 */
export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 8000,
  withCredentials: true, // lets the browser send the HttpOnly refresh cookie
  headers: {
    Accept: 'application/json',
    // Anti-CSRF header required by /auth/login, /auth/refresh and /auth/logout.
    'X-Requested-With': 'XMLHttpRequest',
  },
})

/** Normalised error every UI component can render. */
export class ApiError extends Error {
  readonly status: number | null
  readonly code: string
  readonly details: unknown

  constructor(message: string, status: number | null, code: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface BackendErrorBody {
  error?: { code?: string; message?: string; details?: unknown }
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
      data?.error?.details,
    )
  }

  return new ApiError('An unexpected error occurred.', null, 'unknown')
}

// ---------------------------------------------------------------------------
// Access token: kept in memory only (never localStorage), so a page reload
// forgets it. The HttpOnly refresh cookie then restores the session.
// ---------------------------------------------------------------------------

let accessToken: string | null = null

export function setAccessToken(token: string | null): void {
  accessToken = token
}

export function getAccessToken(): string | null {
  return accessToken
}

let onSessionExpired: (() => void) | null = null

/** AuthContext registers this to learn that the session ended (refresh failed). */
export function setSessionExpiredHandler(handler: (() => void) | null): void {
  onSessionExpired = handler
}

// ---------------------------------------------------------------------------
// Token refresh (single flight)
// ---------------------------------------------------------------------------

const CONFLICT_RETRY_DELAY_MS = 300

let refreshInFlight: Promise<TokenResponse> | null = null

function postRefresh(): Promise<AxiosResponse<TokenResponse>> {
  return apiClient.post<TokenResponse>('/auth/refresh', null, { skipAuthRefresh: true })
}

function isRefreshConflict(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === 409
}

/** 401/403: the server refused the session itself (not a network or server error). */
function isAuthFailure(error: ApiError): boolean {
  return error.status === 401 || error.status === 403
}

/**
 * Exchanges the refresh cookie for a new access token.
 *
 * Single flight: if five requests fail with 401 at the same moment, they all
 * wait for ONE refresh call instead of sending five (which would trip the
 * server's refresh-token reuse detection).
 */
export function refreshSession(): Promise<TokenResponse> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        let response: AxiosResponse<TokenResponse>
        try {
          response = await postRefresh()
        } catch (error) {
          // 409: another tab rotated the cookie a moment ago. The browser now holds
          // the new cookie, so one retry succeeds.
          if (!isRefreshConflict(error)) throw error
          await new Promise((resolve) => setTimeout(resolve, CONFLICT_RETRY_DELAY_MS))
          response = await postRefresh()
        }
        setAccessToken(response.data.access_token)
        return response.data
      } catch (error) {
        const apiError = toApiError(error)
        // Forget the token only when the server rejected the session. After a
        // network blip we keep it, so the next request can try to refresh again.
        if (isAuthFailure(apiError)) setAccessToken(null)
        throw apiError
      } finally {
        refreshInFlight = null
      }
    })()
  }
  return refreshInFlight
}

// ---------------------------------------------------------------------------
// Interceptors
// ---------------------------------------------------------------------------

/** Endpoints whose 401 means "wrong credentials", never "token expired". */
const NO_REFRESH_PATHS = ['/auth/login', '/auth/refresh', '/auth/logout', '/auth/register']

apiClient.interceptors.request.use((config) => {
  if (accessToken && !config.headers.has('Authorization')) {
    config.headers.set('Authorization', `Bearer ${accessToken}`)
  }
  return config
})

apiClient.interceptors.response.use(undefined, async (error: unknown) => {
  if (!axios.isAxiosError(error) || !error.config || error.response?.status !== 401) {
    throw error
  }
  const config = error.config
  const url = config.url ?? ''
  const sentToken = config.headers.has('Authorization')
  if (
    config.skipAuthRefresh ||
    config.authRetried ||
    !sentToken ||
    NO_REFRESH_PATHS.some((path) => url.startsWith(path))
  ) {
    throw error
  }

  let freshToken: string
  try {
    freshToken = (await refreshSession()).access_token
  } catch (refreshError) {
    // The refresh cookie is missing, expired or revoked: the session is over.
    if (isAuthFailure(toApiError(refreshError))) onSessionExpired?.()
    throw refreshError
  }

  config.authRetried = true // retry exactly once: no infinite loops
  config.headers.set('Authorization', `Bearer ${freshToken}`)
  try {
    return await apiClient.request(config)
  } catch (retryError) {
    // 401 even with a brand-new token: the session cannot be used. A 403 here is
    // an ordinary permission error and must NOT sign the user out.
    if (axios.isAxiosError(retryError) && retryError.response?.status === 401) {
      onSessionExpired?.()
    }
    throw retryError
  }
})
