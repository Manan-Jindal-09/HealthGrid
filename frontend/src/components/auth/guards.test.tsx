import { screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as ambulanceService from '../../services/ambulance.service'
import { makeOperatorProfile } from '../../test/fixtures7'
import * as authService from '../../services/auth.service'
import * as hospitalsService from '../../services/hospitals.service'
import * as resourcesService from '../../services/resources.service'
import * as verificationService from '../../services/verification.service'
import { makeHospital, makeSummary, page } from '../../test/fixtures'
import { makeUser, NO_SESSION, renderApp, tokenFor } from '../../test/utils'
import type { UserRole } from '../../types/auth'

vi.mock('../../services/auth.service')
vi.mock('../../services/hospitals.service')
vi.mock('../../services/resources.service')
vi.mock('../../services/verification.service')
vi.mock('../../services/ambulance.service')

function operatorData() {
  vi.mocked(ambulanceService.getOperatorProfile).mockResolvedValue(makeOperatorProfile())
  vi.mocked(ambulanceService.listOperatorAssignments).mockResolvedValue([])
}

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
    renderApp('/account')
    expect(screen.getByText('Checking your session…')).toBeInTheDocument()
  })

  it('ambulance_operator can open the operator view', async () => {
    const user = signedInAs('ambulance_operator')
    operatorData()
    const { router } = renderApp('/operator')
    expect(await screen.findByRole('heading', { level: 1, name: 'Hello, Ravi Driver' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/operator/dashboard')
    expect(screen.getByRole('navigation', { name: 'Operator View' })).toBeInTheDocument()
    expect(screen.getAllByText(user.full_name).length).toBeGreaterThan(0)
  })

  it('patient can open the Patient Portal', async () => {
    const user = signedInAs('patient')
    const { router } = renderApp('/patient')
    expect(await screen.findByRole('heading', { level: 1, name: `Hello, ${user.full_name}` })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/patient/dashboard')
    expect(screen.getByRole('navigation', { name: 'Patient Portal' })).toBeInTheDocument()
  })

  it('hospital_admin can open the Hospital Portal', async () => {
    signedInAs('hospital_admin')
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(makeHospital())
    vi.mocked(resourcesService.getResourceSummary).mockResolvedValue(makeSummary())
    const { router } = renderApp('/hospital')
    expect(await screen.findByRole('heading', { level: 1, name: 'Sunrise Hospital' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/hospital/dashboard')
    expect(screen.getByRole('navigation', { name: 'Hospital Portal' })).toBeInTheDocument()
  })

  it.each(['/verification', '/hospital/verify'])(
    'verification_staff can open the verification area at %s',
    async (path) => {
      signedInAs('verification_staff')
      vi.mocked(verificationService.listHospitalQueue).mockResolvedValue(page([]))
      const { router } = renderApp(path)
      expect(await screen.findByRole('heading', { level: 1, name: 'Verification' })).toBeInTheDocument()
      expect(router.state.location.pathname).toBe('/verification')
    },
  )

  it.each<[UserRole, string]>([
    ['patient', '/hospital/dashboard'],
    ['patient', '/operator/dashboard'],
    ['hospital_admin', '/patient/dashboard'],
    ['hospital_admin', '/hospital/verify'],
    ['hospital_admin', '/verification'],
    ['patient', '/verification'],
    ['ambulance_operator', '/hospital/dashboard'],
    ['verification_staff', '/hospital/resources'],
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
    operatorData()
    const { router } = renderApp('/login')
    expect(await screen.findByRole('heading', { level: 1, name: 'Hello, Ravi Driver' })).toBeInTheDocument()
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
