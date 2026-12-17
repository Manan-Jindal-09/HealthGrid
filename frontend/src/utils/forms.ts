import { ApiError } from '../services/api'

/** After a failed submit, move keyboard focus to the first invalid field. */
export function focusFirstInvalid(form: HTMLFormElement | null): void {
  requestAnimationFrame(() => {
    form?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus()
  })
}

/** Field errors from a backend 422 response, keyed by field name ("body.email" -> "email"). */
export function serverFieldErrors(error: ApiError): Record<string, string> {
  if (error.code !== 'validation_error' || !Array.isArray(error.details)) return {}
  const result: Record<string, string> = {}
  for (const item of error.details as { field?: string; message?: string }[]) {
    const field = item.field?.split('.').pop()
    if (field && item.message && !result[field]) result[field] = item.message
  }
  return result
}

/** Friendly text for a rate-limit (429) error, using the server's retry hint. */
export function rateLimitMessage(error: ApiError, action: string): string {
  const seconds = (error.details as { retry_after_seconds?: number } | undefined)
    ?.retry_after_seconds
  if (!seconds) return `Too many ${action} attempts. Please wait and try again.`
  const minutes = Math.ceil(seconds / 60)
  return `Too many ${action} attempts. Try again in ${minutes} minute${minutes === 1 ? '' : 's'}.`
}
