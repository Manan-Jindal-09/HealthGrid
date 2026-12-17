/** Types mirroring the backend auth/users schemas (backend/app/modules/auth/schemas.py). */

export type UserRole = 'patient' | 'hospital_admin' | 'ambulance_operator' | 'verification_staff'

export interface AuthUser {
  id: string
  email: string
  full_name: string
  phone: string | null
  role: UserRole
  hospital_id: string | null
  is_active: boolean
  is_email_verified: boolean
  last_login_at: string | null
  created_at: string
}

/** GET /api/auth/me: the user plus what the role may do (display hints only). */
export interface CurrentUser extends AuthUser {
  permissions: string[]
}

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  user: AuthUser
}

export interface PatientRegisterPayload {
  full_name: string
  email: string
  password: string
  accept_terms: boolean
}

export interface OperatorRegisterPayload {
  invitation_token: string
  full_name: string
  phone: string | null
  password: string
  accept_terms: boolean
}

export interface InvitationDetails {
  email: string
  role: UserRole
  expires_in_seconds: number
}

export interface PasswordResetRequestResponse {
  message: string
  delivery: 'email' | 'development_response' | 'not_configured'
  dev_reset_token: string | null
  dev_reset_url: string | null
}

export interface ChangePasswordPayload {
  current_password: string
  new_password: string
  new_password_confirm: string
}

export interface ProfileUpdatePayload {
  full_name?: string
  phone?: string | null
}

export interface MessageResponse {
  message: string
}

export const ROLE_LABELS: Record<UserRole, string> = {
  patient: 'Patient',
  hospital_admin: 'Hospital administrator',
  ambulance_operator: 'Ambulance operator',
  verification_staff: 'Verification staff',
}

/** Where each role lands after signing in. */
export const ROLE_HOME: Record<UserRole, string> = {
  patient: '/patient/dashboard',
  hospital_admin: '/hospital/dashboard',
  ambulance_operator: '/operator/dashboard',
  verification_staff: '/verification',
}

/** Name of the role's own area, for navigation. */
export const ROLE_PORTAL_NAME: Record<UserRole, string> = {
  patient: 'Patient Portal',
  hospital_admin: 'Hospital Portal',
  ambulance_operator: 'Operator View',
  verification_staff: 'Verification',
}

/**
 * Mirrors the route guards in routes.tsx: may this role open this path?
 * Used to decide whether "return to the page you wanted" is allowed after login.
 */
export function canAccessPath(role: UserRole, path: string): boolean {
  if (path === '/' || path.startsWith('/account')) return true
  switch (role) {
    case 'patient':
      return path.startsWith('/patient')
    case 'hospital_admin':
      return path.startsWith('/hospital') && !path.startsWith('/hospital/verify')
    case 'ambulance_operator':
      return path.startsWith('/operator')
    case 'verification_staff':
      // /hospital/verify is the Stage 2 address; it redirects to /verification.
      return path.startsWith('/verification') || path.startsWith('/hospital/verify')
  }
}
