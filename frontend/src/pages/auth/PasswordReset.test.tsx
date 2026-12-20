import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as authService from '../../services/auth.service'
import { NO_SESSION, renderApp } from '../../test/utils'

vi.mock('../../services/auth.service')

const GENERIC_MESSAGE = 'If an account exists for that email, a reset link has been issued.'

async function requestReset(email: string) {
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Email address'), email)
  await user.click(screen.getByRole('button', { name: 'Request reset link' }))
}

describe('Forgot password page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
  })

  it('labels the development-only reset link and never claims an email was sent', async () => {
    vi.mocked(authService.requestPasswordReset).mockResolvedValue({
      message: GENERIC_MESSAGE,
      delivery: 'development_response',
      dev_reset_token: 'dev-token-123',
      dev_reset_url: 'http://localhost:5173/reset-password#token=dev-token-123',
    })
    renderApp('/forgot-password')
    await requestReset('patient@example.com')

    expect(await screen.findByText(GENERIC_MESSAGE)).toBeInTheDocument()
    expect(screen.getByText('Development mode: no email was sent')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open the reset link' })).toHaveAttribute(
      'href',
      '/reset-password#token=dev-token-123',
    )
  })

  it('says plainly when email delivery is not configured', async () => {
    vi.mocked(authService.requestPasswordReset).mockResolvedValue({
      message: GENERIC_MESSAGE,
      delivery: 'not_configured',
      dev_reset_token: null,
      dev_reset_url: null,
    })
    renderApp('/forgot-password')
    await requestReset('patient@example.com')

    expect(await screen.findByText('Email delivery is not configured')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open the reset link' })).not.toBeInTheDocument()
  })
})

describe('Reset password page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
  })

  it('explains an incomplete link when the token is missing', async () => {
    renderApp('/reset-password')
    expect(await screen.findByText('This reset link is incomplete')).toBeInTheDocument()
  })

  it('removes the token from the address bar and resets the password', async () => {
    vi.mocked(authService.confirmPasswordReset).mockResolvedValue({ message: 'Password reset.' })
    const { router } = renderApp('/reset-password#token=reset-token-xyz')
    const user = userEvent.setup()

    await waitFor(() => expect(router.state.location.hash).toBe(''))
    await user.type(await screen.findByLabelText('New password'), 'Quiet-River-2026')
    await user.type(screen.getByLabelText('Confirm new password'), 'Quiet-River-2026')
    await user.click(screen.getByRole('button', { name: 'Reset password' }))

    expect(await screen.findByText('Your password has been reset')).toBeInTheDocument()
    expect(authService.confirmPasswordReset).toHaveBeenCalledWith(
      'reset-token-xyz',
      'Quiet-River-2026',
      'Quiet-River-2026',
    )
  })

  it('shows the server error for a used or expired token', async () => {
    vi.mocked(authService.confirmPasswordReset).mockRejectedValue(
      new ApiError('This reset link is invalid or has expired.', 400, 'invalid_reset_token'),
    )
    renderApp('/reset-password#token=used-token')
    const user = userEvent.setup()

    await user.type(await screen.findByLabelText('New password'), 'Quiet-River-2026')
    await user.type(screen.getByLabelText('Confirm new password'), 'Quiet-River-2026')
    await user.click(screen.getByRole('button', { name: 'Reset password' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'This reset link is invalid or has expired.',
    )
  })
})
