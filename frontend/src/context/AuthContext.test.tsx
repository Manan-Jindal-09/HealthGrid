import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '../services/api'
import * as authService from '../services/auth.service'
import { makeUser, NO_SESSION, renderApp, tokenFor } from '../test/utils'

vi.mock('../services/auth.service')

function signedInAsPatient() {
  const user = makeUser('patient')
  vi.mocked(authService.restoreSession).mockResolvedValue(tokenFor(user))
  vi.mocked(authService.fetchCurrentUser).mockResolvedValue(user)
  return user
}

describe('session lifecycle', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.restoreAllMocks()
  })

  it('stays signed out when no session can be restored on page load', async () => {
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
    renderApp('/')

    expect(await screen.findByRole('link', { name: 'Create patient account' })).toBeInTheDocument()
    expect(authService.fetchCurrentUser).not.toHaveBeenCalled()
  })

  it('signs out through the API and returns to the overview', async () => {
    const user = signedInAsPatient()
    vi.mocked(authService.logout).mockResolvedValue()
    const { router } = renderApp('/patient/dashboard')
    await screen.findByText(user.full_name)

    await userEvent.setup().click(screen.getByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('link', { name: 'Create patient account' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
    expect(authService.logout).toHaveBeenCalledTimes(1)
  })

  it('still signs out locally when the logout request fails', async () => {
    signedInAsPatient()
    vi.mocked(authService.logout).mockRejectedValue(
      new api.ApiError('Cannot reach the HealthGrid API.', null, 'network_error'),
    )
    renderApp('/patient/dashboard')

    await userEvent.setup().click(await screen.findByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('link', { name: 'Create patient account' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument()
  })

  it('sends the user to sign in, with a notice, when the session ends mid-use', async () => {
    const captured: { expire?: () => void } = {}
    vi.spyOn(api, 'setSessionExpiredHandler').mockImplementation((handler) => {
      if (handler) captured.expire = handler
    })
    signedInAsPatient()
    const { router } = renderApp('/patient/dashboard')
    await screen.findByRole('heading', { level: 1, name: 'Patient Portal' })

    act(() => captured.expire?.())

    expect(
      await screen.findByText('Your session has ended. Please sign in again.'),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })

  it('signs the user out after a password change and explains why', async () => {
    signedInAsPatient()
    vi.mocked(authService.changePassword).mockResolvedValue({ message: 'Password changed.' })
    const { router } = renderApp('/account')
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Current password'), 'Old-Password-123')
    await user.type(screen.getByLabelText('New password'), 'Quiet-River-2026')
    await user.type(screen.getByLabelText('Confirm new password'), 'Quiet-River-2026')
    await user.click(screen.getByRole('button', { name: 'Change password' }))

    expect(await screen.findByText(/password changed\. you have been signed out/i)).toBeInTheDocument()
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(authService.changePassword).toHaveBeenCalledWith({
      current_password: 'Old-Password-123',
      new_password: 'Quiet-River-2026',
      new_password_confirm: 'Quiet-River-2026',
    })
  })

  it('shows the server error when the current password is wrong', async () => {
    signedInAsPatient()
    vi.mocked(authService.changePassword).mockRejectedValue(
      new api.ApiError('Your current password is incorrect.', 400, 'invalid_current_password'),
    )
    renderApp('/account')
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('Current password'), 'Wrong-Password-123')
    await user.type(screen.getByLabelText('New password'), 'Quiet-River-2026')
    await user.type(screen.getByLabelText('Confirm new password'), 'Quiet-River-2026')
    await user.click(screen.getByRole('button', { name: 'Change password' }))

    expect(await screen.findByText('Your current password is incorrect.')).toBeInTheDocument()
    expect(screen.getByLabelText('Current password')).toHaveAttribute('aria-invalid', 'true')
  })
})
