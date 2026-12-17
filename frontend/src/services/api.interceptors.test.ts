import {
  AxiosError,
  type AxiosAdapter,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from 'axios'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  apiClient,
  ApiError,
  getAccessToken,
  refreshSession,
  setAccessToken,
  setSessionExpiredHandler,
} from './api'

interface Reply {
  status: number
  data?: unknown
}

type Handler = (config: InternalAxiosRequestConfig) => Reply | Promise<Reply>

interface RecordedCall {
  url: string
  authorization: string | null
  csrfHeader: string | null
}

let calls: RecordedCall[] = []
let handler: Handler = () => ({ status: 200 })

function headerValue(config: InternalAxiosRequestConfig, name: string): string | null {
  const value = config.headers.get(name)
  return typeof value === 'string' ? value : null
}

/** Fake transport for apiClient: records every request and answers with `handler`. */
const fakeAdapter: AxiosAdapter = async (config) => {
  calls.push({
    url: config.url ?? '',
    authorization: headerValue(config, 'Authorization'),
    csrfHeader: headerValue(config, 'X-Requested-With'),
  })
  const reply = await handler(config)
  const response: AxiosResponse = {
    data: reply.data ?? {},
    status: reply.status,
    statusText: String(reply.status),
    headers: {},
    config,
  }
  if (reply.status < 400) return response
  throw new AxiosError(
    `Request failed with status code ${reply.status}`,
    AxiosError.ERR_BAD_REQUEST,
    config,
    null,
    response,
  )
}

const tokenReply = (token: string): Reply => ({
  status: 200,
  data: { access_token: token, token_type: 'bearer', expires_in: 900, user: {} },
})

const errorReply = (status: number, code: string): Reply => ({
  status,
  data: { error: { code, message: `error: ${code}`, details: null } },
})

/** A protected endpoint that accepts only `validToken`. */
function protectedEndpoint(validToken: string, config: InternalAxiosRequestConfig): Reply {
  return headerValue(config, 'Authorization') === `Bearer ${validToken}`
    ? { status: 200, data: { url: config.url } }
    : errorReply(401, 'token_expired')
}

const originalAdapter = apiClient.defaults.adapter

beforeEach(() => {
  calls = []
  handler = () => ({ status: 200 })
  apiClient.defaults.adapter = fakeAdapter
  setAccessToken(null)
  setSessionExpiredHandler(null)
})

afterEach(() => {
  apiClient.defaults.adapter = originalAdapter
  setAccessToken(null)
  setSessionExpiredHandler(null)
})

describe('request interceptor', () => {
  it('sends the in-memory access token as a Bearer header', async () => {
    setAccessToken('token-1')
    await apiClient.get('/users/me')
    expect(calls[0].authorization).toBe('Bearer token-1')
  })

  it('sends no Authorization header when signed out', async () => {
    await apiClient.get('/health')
    expect(calls[0].authorization).toBeNull()
  })

  it('always sends the anti-CSRF header', async () => {
    await apiClient.post('/auth/logout')
    expect(calls[0].csrfHeader).toBe('XMLHttpRequest')
  })
})

describe('token refresh on 401', () => {
  it('refreshes an expired access token and retries the request once', async () => {
    setAccessToken('expired')
    handler = (config) =>
      config.url === '/auth/refresh' ? tokenReply('fresh') : protectedEndpoint('fresh', config)

    const response = await apiClient.get('/users/me')

    expect(response.data).toEqual({ url: '/users/me' })
    expect(calls.map((call) => call.url)).toEqual(['/users/me', '/auth/refresh', '/users/me'])
    expect(calls[2].authorization).toBe('Bearer fresh')
    expect(getAccessToken()).toBe('fresh')
  })

  it('shares ONE refresh call between concurrent 401 responses (single flight)', async () => {
    setAccessToken('expired')
    let refreshCalls = 0
    handler = async (config) => {
      if (config.url !== '/auth/refresh') return protectedEndpoint('fresh', config)
      refreshCalls += 1
      await new Promise((resolve) => setTimeout(resolve, 20))
      return tokenReply('fresh')
    }

    const responses = await Promise.all(['/a', '/b', '/c'].map((url) => apiClient.get(url)))

    expect(refreshCalls).toBe(1)
    expect(responses.map((response) => (response.data as { url: string }).url)).toEqual([
      '/a',
      '/b',
      '/c',
    ])
  })

  it('retries the refresh once after a 409 conflict (another tab rotated the cookie)', async () => {
    let refreshCalls = 0
    handler = () => {
      refreshCalls += 1
      return refreshCalls === 1 ? errorReply(409, 'refresh_conflict') : tokenReply('fresh')
    }

    await expect(refreshSession()).resolves.toMatchObject({ access_token: 'fresh' })
    expect(refreshCalls).toBe(2)
  })

  it.each(['/auth/login', '/auth/refresh', '/auth/logout', '/auth/register'])(
    'never refreshes after a 401 from %s',
    async (url) => {
      setAccessToken('token')
      handler = () => errorReply(401, 'invalid_credentials')

      await expect(apiClient.post(url, {})).rejects.toBeInstanceOf(AxiosError)
      expect(calls.map((call) => call.url)).toEqual([url])
    },
  )

  it('does not refresh when the failed request carried no token', async () => {
    handler = () => errorReply(401, 'not_authenticated')
    await expect(apiClient.get('/users/me')).rejects.toBeInstanceOf(AxiosError)
    expect(calls).toHaveLength(1)
  })

  it('retries only once, then reports the session as expired (no infinite loop)', async () => {
    setAccessToken('expired')
    const onExpired = vi.fn()
    setSessionExpiredHandler(onExpired)
    handler = (config) =>
      config.url === '/auth/refresh' ? tokenReply('fresh') : errorReply(401, 'invalid_token')

    await expect(apiClient.get('/users/me')).rejects.toBeInstanceOf(AxiosError)

    expect(calls.map((call) => call.url)).toEqual(['/users/me', '/auth/refresh', '/users/me'])
    expect(onExpired).toHaveBeenCalledTimes(1)
  })

  it('reports the session as expired when the server rejects the refresh', async () => {
    setAccessToken('expired')
    const onExpired = vi.fn()
    setSessionExpiredHandler(onExpired)
    handler = (config) =>
      config.url === '/auth/refresh'
        ? errorReply(401, 'session_revoked')
        : errorReply(401, 'token_expired')

    const error = await apiClient.get('/users/me').catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).code).toBe('session_revoked')
    expect(onExpired).toHaveBeenCalledTimes(1)
    expect(getAccessToken()).toBeNull()
  })

  it('keeps the user signed in when the retried request is only forbidden (403)', async () => {
    setAccessToken('expired')
    const onExpired = vi.fn()
    setSessionExpiredHandler(onExpired)
    handler = (config) => {
      if (config.url === '/auth/refresh') return tokenReply('fresh')
      return headerValue(config, 'Authorization') === 'Bearer fresh'
        ? errorReply(403, 'role_not_allowed')
        : errorReply(401, 'token_expired')
    }

    await expect(apiClient.get('/hospitals/123')).rejects.toBeInstanceOf(AxiosError)
    expect(onExpired).not.toHaveBeenCalled()
    expect(getAccessToken()).toBe('fresh')
  })

  it('keeps the token after a network failure during refresh, so a later retry can work', async () => {
    setAccessToken('expired')
    const onExpired = vi.fn()
    setSessionExpiredHandler(onExpired)
    handler = (config) => {
      if (config.url === '/auth/refresh') {
        throw new AxiosError('Network Error', AxiosError.ERR_NETWORK, config)
      }
      return errorReply(401, 'token_expired')
    }

    const error = await apiClient.get('/users/me').catch((caught: unknown) => caught)

    expect((error as ApiError).code).toBe('network_error')
    expect(onExpired).not.toHaveBeenCalled()
    expect(getAccessToken()).toBe('expired')
  })
})
