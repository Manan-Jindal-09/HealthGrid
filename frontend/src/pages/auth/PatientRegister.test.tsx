import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as authService from '../../services/auth.service'
import { makeUser, NO_SESSION, renderApp, tokenFor } from '../../test/utils'

vi.mock('../../services/auth.service')

const STRONG_PASSWORD = 'Quiet-River-2026'

interface FormValues {
  name?: string
  email?: string
  password?: string
  confirm?: string
  acceptTerms?: boolean
}

async function submitForm(values: FormValues) {
  const user = userEvent.setup()
  await screen.findByRole('heading', { name: 'Create a patient account' })
  if (values.name) await user.type(screen.getByLabelText('Full name'), values.name)
  if (values.email) await user.type(screen.getByLabelText('Email address'), values.email)
  if (values.password) await user.type(screen.getByLabelText('Password'), values.password)
  if (values.confirm) await user.type(screen.getByLabelText('Confirm password'), values.confirm)
  if (values.acceptTerms) await user.click(screen.getByRole('checkbox'))
  await user.click(screen.getByRole('button', { name: 'Create account' }))
}

const VALID: FormValues = {
  name: 'Asha Verma',
  email: 'asha@example.com',
  password: STRONG_PASSWORD,
  confirm: STRONG_PASSWORD,
  acceptTerms: true,
}

describe('Patient registration page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
  })

  it('validates every field before calling the API', async () => {
    renderApp('/register')
    await submitForm({})

    expect(screen.getByText('Enter your full name.')).toBeInTheDocument()
    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByText('Choose a password that meets every requirement.')).toBeInTheDocument()
    expect(screen.getByText('Re-enter your password.')).toBeInTheDocument()
    expect(screen.getByText('You must accept the terms of use to continue.')).toBeInTheDocument()
    expect(authService.registerPatient).not.toHaveBeenCalled()
  })

  it('clears a field error as soon as the user corrects that field', async () => {
    renderApp('/register')
    await submitForm({})
    expect(screen.getByText('Enter your full name.')).toBeInTheDocument()

    await userEvent.setup().type(screen.getByLabelText('Full name'), 'Asha Verma')

    expect(screen.queryByText('Enter your full name.')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Full name')).not.toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
  })

  it('rejects a password that breaks the policy', async () => {
    renderApp('/register')
    await submitForm({ ...VALID, password: 'abcdefghijkl', confirm: 'abcdefghijkl' })

    expect(screen.getByText('Choose a password that meets every requirement.')).toBeInTheDocument()
    expect(authService.registerPatient).not.toHaveBeenCalled()
  })

  it('rejects mismatched passwords', async () => {
    renderApp('/register')
    await submitForm({ ...VALID, confirm: 'Quiet-River-2027' })

    expect(screen.getByText('The passwords do not match.')).toBeInTheDocument()
    expect(authService.registerPatient).not.toHaveBeenCalled()
  })

  it('shows a duplicate-email error from the server on the email field', async () => {
    vi.mocked(authService.registerPatient).mockRejectedValue(
      new ApiError('Email already registered.', 409, 'email_already_registered'),
    )
    renderApp('/register')
    await submitForm(VALID)

    expect(
      await screen.findByText('An account with this email already exists. Sign in instead.'),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Email address')).toHaveAttribute('aria-invalid', 'true')
  })

  it('creates the account, signs in and opens the patient portal', async () => {
    const patient = makeUser('patient', { full_name: 'Asha Verma', email: 'asha@example.com' })
    vi.mocked(authService.registerPatient).mockResolvedValue(patient)
    vi.mocked(authService.login).mockResolvedValue(tokenFor(patient))
    vi.mocked(authService.fetchCurrentUser).mockResolvedValue(patient)
    const { router } = renderApp('/register')

    await submitForm(VALID)

    await waitFor(() => expect(router.state.location.pathname).toBe('/patient/dashboard'))
    expect(authService.registerPatient).toHaveBeenCalledWith({
      full_name: 'Asha Verma',
      email: 'asha@example.com',
      password: STRONG_PASSWORD,
      accept_terms: true,
    })
    expect(authService.login).toHaveBeenCalledWith('asha@example.com', STRONG_PASSWORD, false)
  })
})
