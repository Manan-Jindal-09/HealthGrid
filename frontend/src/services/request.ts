import { toApiError } from './api'

/** Awaits an Axios call and returns its data, converting any failure into ApiError. */
export async function unwrap<T>(call: Promise<{ data: T }>): Promise<T> {
  try {
    return (await call).data
  } catch (error) {
    throw toApiError(error)
  }
}

/** Drops undefined/empty values so they are not sent as query parameters. */
export function cleanParams(params: object): Record<string, string | number | boolean> {
  return Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== ''),
  )
}
