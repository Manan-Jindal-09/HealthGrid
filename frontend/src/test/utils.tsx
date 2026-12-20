import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider, type InitialEntry } from 'react-router'
import { AuthProvider } from '../context/AuthContext'
import { RealtimeProvider } from '../context/RealtimeContext'
import { vi } from 'vitest'
import { ApiError } from '../services/api'
import * as authService from '../services/auth.service'
import { routes } from '../routes'
import type { CurrentUser, UserRole } from '../types/auth'

/** Renders the real route table inside the real AuthProvider at the given URL. */
export function renderApp(entry: InitialEntry) {
  const router = createMemoryRouter(routes, { initialEntries: [entry] })
  const view = render(
    <AuthProvider>
      <RealtimeProvider>
        <RouterProvider router={router} />
      </RealtimeProvider>
    </AuthProvider>,
  )
  return { router, ...view }
}

export function makeUser(role: UserRole, overrides: Partial<CurrentUser> = {}): CurrentUser {
  return {
    id: `id-${role}`,
    email: `${role}@example.com`,
    full_name: `Test ${role.replace('_', ' ')}`,
    phone: null,
    role,
    hospital_id: role === 'hospital_admin' ? 'hospital-1' : null,
    is_active: true,
    is_email_verified: false,
    last_login_at: null,
    created_at: '2026-12-17T00:00:00Z',
    permissions: [],
    ...overrides,
  }
}

export const NO_SESSION = new ApiError('You are not signed in.', 401, 'refresh_token_missing')

export function tokenFor(user: CurrentUser) {
  return { access_token: 'access-token', token_type: 'bearer' as const, expires_in: 900, user }
}

/**
 * Restores a session for ``role``. The calling test file must
 * ``vi.mock('../../services/auth.service')`` (vi.mocked only casts).
 */
export function signInAs(role: UserRole, overrides: Partial<CurrentUser> = {}): CurrentUser {
  const user = makeUser(role, overrides)
  vi.mocked(authService.restoreSession).mockResolvedValue(tokenFor(user))
  vi.mocked(authService.fetchCurrentUser).mockResolvedValue(user)
  return user
}
