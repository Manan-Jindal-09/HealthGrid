import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as authService from '../../services/auth.service'
import { makeUser, NO_SESSION, renderApp, tokenFor } from '../../test/utils'
import type { UserRole } from '../../types/auth'

vi.mock('../../services/auth.service')

async function fillAndSubmit(email: string, password: string) {
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Email address'), email)
  await user.type(screen.getByLabelText('Password'), password)
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
}

describe('Login page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
  })

  it('validates the form before calling the API', async () => {
    const user = userEvent.setup()
    renderApp('/login')
    await user.click(await screen.findByRole('button', { name: 'Sign in' }))

    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByText('Enter your password.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email address')).toHaveAttribute('aria-invalid', 'true')
    expect(authService.login).not.toHaveBeenCalled()
  })

  it('rejects a malformed email address', async () => {
    renderApp('/login')
    await fillAndSubmit('not-an-email', 'whatever')
    expect(screen.getByText('Enter a valid email address.')).toBeInTheDocument()
    expect(authService.login).not.toHaveBeenCalled()
  })

  it('shows the server error and re-enables the form', async () => {
    vi.mocked(authService.login).mockRejectedValue(
      new ApiError('Incorrect email or password.', 401, 'invalid_credentials'),
    )
    renderApp('/login')
    await fillAndSubmit('patient@example.com', 'Wrong-Password-1')

    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password.')
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled()
  })

  it('shows a loading state while signing in', async () => {
    vi.mocked(authService.login).mockReturnValue(new Promise(() => {}))
    renderApp('/login')
    await fillAndSubmit('patient@example.com', 'Correct-Horse-42')

    const button = screen.getByRole('button', { name: /signing in/i })
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('aria-busy', 'true')
  })

  it('explains rate limiting with the retry time', async () => {
    vi.mocked(authService.login).mockRejectedValue(
      new ApiError('Too many attempts.', 429, 'too_many_requests', { retry_after_seconds: 600 }),
    )
    renderApp('/login')
    await fillAndSubmit('patient@example.com', 'Wrong-Password-1')
    expect(await screen.findByRole('alert')).toHaveTextContent('Try again in 10 minutes')
  })

  it.each<[UserRole, string]>([
    ['patient', '/patient/dashboard'],
    ['hospital_admin', '/hospital/dashboard'],
    ['ambulance_operator', '/operator/dashboard'],
    ['verification_staff', '/hospital/verify'],
  ])('sends a %s to %s after signing in', async (role, home) => {
    const signedIn = makeUser(role)
    vi.mocked(authService.login).mockResolvedValue(tokenFor(signedIn))
    vi.mocked(authService.fetchCurrentUser).mockResolvedValue(signedIn)
    const { router } = renderApp('/login')

    await fillAndSubmit(signedIn.email, 'Correct-Horse-42')

    await waitFor(() => expect(router.state.location.pathname).toBe(home))
    expect(authService.login).toHaveBeenCalledWith(signedIn.email, 'Correct-Horse-42', false)
  })

  it('returns to the originally requested page after signing in', async () => {
    const signedIn = makeUser('patient')
    vi.mocked(authService.login).mockResolvedValue(tokenFor(signedIn))
    vi.mocked(authService.fetchCurrentUser).mockResolvedValue(signedIn)
    const { router } = renderApp('/account')

    await screen.findByRole('heading', { name: 'Sign in to HealthGrid' })
    await fillAndSubmit(signedIn.email, 'Correct-Horse-42')

    await waitFor(() => expect(router.state.location.pathname).toBe('/account'))
  })

  it('passes "keep me signed in" to the API', async () => {
    const signedIn = makeUser('patient')
    vi.mocked(authService.login).mockResolvedValue(tokenFor(signedIn))
    vi.mocked(authService.fetchCurrentUser).mockResolvedValue(signedIn)
    const user = userEvent.setup()
    renderApp('/login')

    await user.click(await screen.findByLabelText(/keep me signed in/i))
    await fillAndSubmit(signedIn.email, 'Correct-Horse-42')

    await waitFor(() =>
      expect(authService.login).toHaveBeenCalledWith(signedIn.email, 'Correct-Horse-42', true),
    )
  })

  it('toggles password visibility', async () => {
    const user = userEvent.setup()
    renderApp('/login')
    const password = await screen.findByLabelText('Password')
    expect(password).toHaveAttribute('type', 'password')
    await user.click(screen.getByRole('button', { name: 'Show password' }))
    expect(password).toHaveAttribute('type', 'text')
  })
})
