import type {
  AuthUser,
  ChangePasswordPayload,
  CurrentUser,
  InvitationDetails,
  MessageResponse,
  OperatorRegisterPayload,
  PasswordResetRequestResponse,
  PatientRegisterPayload,
  TokenResponse,
} from '../types/auth'
import { apiClient, refreshSession, setAccessToken, toApiError } from './api'

/** Runs a request and converts failures into ApiError. */
async function request<T>(call: Promise<{ data: T }>): Promise<T> {
  try {
    return (await call).data
  } catch (error) {
    throw toApiError(error)
  }
}

export async function login(
  email: string,
  password: string,
  rememberMe: boolean,
): Promise<TokenResponse> {
  const data = await request(
    apiClient.post<TokenResponse>(
      '/auth/login',
      { email, password, remember_me: rememberMe },
      { skipAuthRefresh: true },
    ),
  )
  setAccessToken(data.access_token)
  return data
}

/** At app start: use the HttpOnly refresh cookie (if any) to get an access token. */
export function restoreSession(): Promise<TokenResponse> {
  return refreshSession()
}

export async function logout(): Promise<void> {
  try {
    await request(apiClient.post<MessageResponse>('/auth/logout', null, { skipAuthRefresh: true }))
  } finally {
    setAccessToken(null)
  }
}

export function fetchCurrentUser(signal?: AbortSignal): Promise<CurrentUser> {
  return request(apiClient.get<CurrentUser>('/auth/me', { signal }))
}

export function registerPatient(payload: PatientRegisterPayload): Promise<AuthUser> {
  return request(apiClient.post<AuthUser>('/auth/register', { ...payload, role: 'patient' }))
}

export function verifyInvitation(invitationToken: string): Promise<InvitationDetails> {
  return request(
    apiClient.post<InvitationDetails>('/auth/invitations/verify', {
      invitation_token: invitationToken,
    }),
  )
}

export function registerOperator(payload: OperatorRegisterPayload): Promise<AuthUser> {
  return request(apiClient.post<AuthUser>('/auth/register/ambulance-operator', payload))
}

/** Changes the password. The server then ends every session, so we forget the token. */
export async function changePassword(payload: ChangePasswordPayload): Promise<MessageResponse> {
  const data = await request(apiClient.post<MessageResponse>('/auth/change-password', payload))
  setAccessToken(null)
  return data
}

export function requestPasswordReset(email: string): Promise<PasswordResetRequestResponse> {
  return request(
    apiClient.post<PasswordResetRequestResponse>('/auth/password-reset/request', { email }),
  )
}

export function confirmPasswordReset(
  token: string,
  newPassword: string,
  newPasswordConfirm: string,
): Promise<MessageResponse> {
  return request(
    apiClient.post<MessageResponse>('/auth/password-reset/confirm', {
      token,
      new_password: newPassword,
      new_password_confirm: newPasswordConfirm,
    }),
  )
}
