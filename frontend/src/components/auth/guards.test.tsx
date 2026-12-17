import { screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as authService from '../../services/auth.service'
import { makeUser, NO_SESSION, renderApp, tokenFor } from '../../test/utils'
import type { UserRole } from '../../types/auth'

vi.mock('../../services/auth.service')

function signedInAs(role: UserRole) {
  const user = makeUser(role)
  vi.mocked(authService.restoreSession).mockResolvedValue(tokenFor(user))
  vi.mocked(authService.fetchCurrentUser).mockResolvedValue(user)
  return user
}

describe('route guards', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it('sends visitors from a protected page to the login page', async () => {
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
    const { router } = renderApp('/patient/dashboard')

    expect(
      await screen.findByRole('heading', { name: 'Sign in to HealthGrid' }),
    ).toBeInTheDocument()
    expect(screen.getByText('Please sign in to continue.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })

  it('shows a loading state while the session is being restored', () => {
    vi.mocked(authService.restoreSession).mockReturnValue(new Promise(() => {}))
    renderApp('/patient/dashboard')
    expect(screen.getByRole('status')).toHaveTextContent('Checking your session')
  })

  it.each<[UserRole, string, string]>([
    ['patient', '/patient/dashboard', 'Patient Portal'],
    ['hospital_admin', '/hospital/dashboard', 'Hospital Portal'],
    ['ambulance_operator', '/operator/dashboard', 'Ambulance Operator'],
    ['verification_staff', '/hospital/verify', 'Verification'],
  ])('%s can open %s', async (role, path, heading) => {
    const user = signedInAs(role)
    renderApp(path)
    expect(await screen.findByRole('heading', { level: 1, name: heading })).toBeInTheDocument()
    expect(screen.getByText(new RegExp(`signed in as ${user.full_name}`, 'i'))).toBeInTheDocument()
  })

  it.each<[UserRole, string]>([
    ['patient', '/hospital/dashboard'],
    ['patient', '/operator/dashboard'],
    ['hospital_admin', '/patient/dashboard'],
    ['hospital_admin', '/hospital/verify'],
    ['ambulance_operator', '/hospital/dashboard'],
    ['verification_staff', '/hospital/dashboard'],
    ['verification_staff', '/patient/dashboard'],
  ])('%s is refused at %s', async (role, path) => {
    signedInAs(role)
    const { router } = renderApp(path)
    expect(await screen.findByRole('heading', { name: 'Not permitted' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/forbidden')
  })

  it('redirects a signed-in user away from the login page to their portal', async () => {
    signedInAs('ambulance_operator')
    const { router } = renderApp('/login')
    expect(
      await screen.findByRole('heading', { level: 1, name: 'Ambulance Operator' }),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operator/dashboard')
  })

  it('restores the session on page load and shows the signed-in user', async () => {
    const user = signedInAs('patient')
    renderApp('/')
    expect(await screen.findByText(user.full_name)).toBeInTheDocument()
    expect(authService.restoreSession).toHaveBeenCalled()
    expect(screen.getAllByRole('button', { name: /sign out/i }).length).toBeGreaterThan(0)
  })
})
