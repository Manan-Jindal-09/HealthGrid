/**
 * Client-side validation that mirrors the backend rules
 * (backend/app/modules/auth/schemas.py). It gives instant feedback only:
 * the backend validates every request again and is the source of truth.
 */

export const PASSWORD_MIN_LENGTH = 12
export const PASSWORD_MAX_LENGTH = 128

const COMMON_PASSWORDS = new Set([
  'password1234',
  'password12345',
  'password123456',
  'passw0rd1234',
  'qwerty123456',
  'qwertyuiop12',
  'qwertyuiop123',
  '123456789abc',
  'abc123456789',
  'letmein12345',
  'welcome12345',
  'iloveyou1234',
  'admin1234567',
  'healthgrid123',
  'healthgrid1234',
  'hospital1234',
  'changeme1234',
])

export interface PasswordRule {
  id: 'length' | 'letter' | 'number' | 'common'
  label: string
  met: boolean
}

export function passwordRules(password: string): PasswordRule[] {
  return [
    {
      id: 'length',
      label: `At least ${PASSWORD_MIN_LENGTH} characters`,
      met: password.length >= PASSWORD_MIN_LENGTH && password.length <= PASSWORD_MAX_LENGTH,
    },
    { id: 'letter', label: 'Contains a letter', met: /[A-Za-z]/.test(password) },
    { id: 'number', label: 'Contains a number', met: /\d/.test(password) },
    {
      id: 'common',
      label: 'Not a commonly used password',
      met: password.length > 0 && !COMMON_PASSWORDS.has(password.toLowerCase()),
    },
  ]
}

export function isStrongPassword(password: string): boolean {
  return passwordRules(password).every((rule) => rule.met)
}

/** Pragmatic format check; the backend performs full RFC validation. */
export function isValidEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email.trim())
}

export function isValidPhone(phone: string): boolean {
  const trimmed = phone.trim()
  return trimmed.length >= 7 && trimmed.length <= 32 && /^\+?[0-9 ()-]+$/.test(trimmed)
}
