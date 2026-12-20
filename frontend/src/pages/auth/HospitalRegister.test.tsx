import { screen, waitFor } from '@testing-library/react'
import userEvent, { type UserEvent } from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as authService from '../../services/auth.service'
import * as hospitalsService from '../../services/hospitals.service'
import { makeHospital } from '../../test/fixtures'
import { makeUser, NO_SESSION, renderApp, tokenFor } from '../../test/utils'

vi.mock('../../services/auth.service')
vi.mock('../../services/hospitals.service')

const PASSWORD = 'Correct-Horse-42-Battery'

/** Click + paste: much faster than typing every character in this long form. */
async function fill(user: UserEvent, label: string, value: string) {
  await user.click(screen.getByLabelText(label))
  await user.paste(value)
}

async function fillValidForm(user: UserEvent) {
  await screen.findByLabelText('Hospital name')
  await fill(user, 'Hospital name', 'Sunrise Hospital')
  await fill(user, 'Registration / licence number', 'MH-PUNE-2026-0001')
  await user.selectOptions(screen.getByLabelText('Hospital type'), 'multispecialty_hospital')
  await user.selectOptions(screen.getByLabelText('Ownership'), 'private')
  await fill(user, 'Official email', 'contact@sunrise.example')
  await fill(user, 'Main phone', '+91 20 4000 1000')
  await fill(user, 'Street address', '12 Example Road')
  await fill(user, 'City', 'Pune')
  await fill(user, 'State', 'Maharashtra')
  await fill(user, 'Postal code', '411005')
  await fill(user, 'Latitude', '18.5308')
  await fill(user, 'Longitude', '73.8475')
  await fill(user, 'Full name', 'Asha Kulkarni')
  await fill(user, 'Work email', 'asha@sunrise.example')
  await fill(user, 'Password', PASSWORD)
  await fill(user, 'Confirm password', PASSWORD)
  await user.click(screen.getByLabelText(/I am authorized/))
  await user.click(screen.getByLabelText(/I accept the terms/))
}

describe('Hospital registration', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(authService.restoreSession).mockRejectedValue(NO_SESSION)
  })

  it('validates every section before calling the API', async () => {
    const user = userEvent.setup()
    renderApp('/register/hospital')
    await user.click(await screen.findByRole('button', { name: 'Submit for verification' }))

    expect(screen.getByLabelText('Hospital name')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('Choose the hospital type.')).toBeInTheDocument()
    expect(screen.getByText('Latitude must be between -90 and 90.')).toBeInTheDocument()
    expect(screen.getByText('Confirm that you are authorized to register this hospital.')).toBeInTheDocument()
    expect(hospitalsService.registerHospital).not.toHaveBeenCalled()
  })

  it('submits a pending registration and signs the administrator in', async () => {
    const admin = makeUser('hospital_admin', { email: 'asha@sunrise.example' })
    vi.mocked(hospitalsService.registerHospital).mockResolvedValue({
      message: 'Hospital registered.',
      hospital: makeHospital({ verification_status: 'pending' }),
      admin,
    })
    vi.mocked(authService.login).mockResolvedValue(tokenFor(admin))
    vi.mocked(authService.fetchCurrentUser).mockResolvedValue(admin)
    const user = userEvent.setup()
    const { router } = renderApp('/register/hospital')
    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Submit for verification' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/hospital/dashboard'))
    const payload = vi.mocked(hospitalsService.registerHospital).mock.calls[0][0]
    expect(payload.hospital).toMatchObject({
      name: 'Sunrise Hospital',
      hospital_type: 'multispecialty_hospital',
      latitude: 18.5308,
      longitude: 73.8475,
    })
    expect(payload.admin).toMatchObject({ email: 'asha@sunrise.example', password_confirm: PASSWORD })
    expect(payload).not.toHaveProperty('role')
    expect(authService.login).toHaveBeenCalledWith('asha@sunrise.example', PASSWORD, false)
  })

  it('shows a duplicate registration number on its field', async () => {
    vi.mocked(hospitalsService.registerHospital).mockRejectedValue(
      new ApiError('A hospital with this registration number is already registered.', 409, 'registration_number_taken'),
    )
    const user = userEvent.setup()
    renderApp('/register/hospital')
    await fillValidForm(user)
    await user.click(screen.getByRole('button', { name: 'Submit for verification' }))

    expect(await screen.findByText(/already registered/)).toBeInTheDocument()
    expect(screen.getByLabelText('Registration / licence number')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('button', { name: 'Submit for verification' })).toBeEnabled()
    expect(authService.login).not.toHaveBeenCalled()
  })
})
