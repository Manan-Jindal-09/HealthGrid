import { AxiosError, AxiosHeaders } from 'axios'
import { describe, expect, it } from 'vitest'
import { ApiError, toApiError } from './apiClient'

function axiosErrorWithResponse(status: number, data: unknown): AxiosError {
  const config = { headers: new AxiosHeaders() }
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data,
  })
}

describe('toApiError', () => {
  it('uses the backend error envelope message and code', () => {
    const error = toApiError(
      axiosErrorWithResponse(404, { error: { code: 'not_found', message: 'Hospital not found.' } }),
    )
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(404)
    expect(error.code).toBe('not_found')
    expect(error.message).toBe('Hospital not found.')
  })

  it('reports a network error when there is no response', () => {
    const error = toApiError(new AxiosError('Network Error', AxiosError.ERR_NETWORK))
    expect(error.status).toBeNull()
    expect(error.code).toBe('network_error')
  })

  it('reports a timeout distinctly', () => {
    const error = toApiError(new AxiosError('timeout', AxiosError.ECONNABORTED))
    expect(error.code).toBe('timeout')
  })

  it('wraps unknown values', () => {
    expect(toApiError('boom').code).toBe('unknown')
  })
})
