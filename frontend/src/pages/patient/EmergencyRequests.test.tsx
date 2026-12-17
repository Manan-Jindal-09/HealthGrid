import { screen, waitFor, within } from '@testing-library/react'
import userEvent, { type UserEvent } from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as discoveryService from '../../services/discovery.service'
import * as emergencyService from '../../services/emergency.service'
import * as patientsService from '../../services/patients.service'
import { page } from '../../test/fixtures'
import { makeDiscoveryHospital, makeHospitalRequest, makeProfile, makeRequestDetail } from '../../test/fixtures4'
import { renderApp, signInAs } from '../../test/utils'

vi.mock('../../services/auth.service')
vi.mock('../../services/patients.service')
vi.mock('../../services/discovery.service')
vi.mock('../../services/emergency.service')

/** The form ignores a submit click within 800 ms of the review step appearing. */
const reviewSettles = () => new Promise((resolve) => setTimeout(resolve, 900))

async function next(user: UserEvent) {
  await user.click(screen.getByRole('button', { name: 'Next' }))
}

describe('Emergency request form', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
    vi.mocked(discoveryService.searchHospitals).mockResolvedValue(page([makeDiscoveryHospital()]))
  })

  it('validates each step and submits once with an idempotency key', async () => {
    vi.mocked(emergencyService.createEmergencyRequest).mockResolvedValue(makeRequestDetail())
    vi.mocked(emergencyService.getMyRequest).mockResolvedValue(makeRequestDetail())
    const user = userEvent.setup()
    const { router } = renderApp('/patient/emergency/new')

    expect(await screen.findByRole('note')).toHaveTextContent('contact your local emergency services')
    await next(user)
    expect(screen.getByRole('alert')).toHaveTextContent('Choose the kind of help you need.')
    await user.click(screen.getByLabelText('ICU requirement'))
    await next(user)
    expect(screen.getByText(/self-reported/)).toBeInTheDocument()
    await user.click(screen.getByLabelText(/^High/))
    await next(user)
    await user.type(screen.getByLabelText('Brief description (optional)'), 'Breathing difficulty')
    await user.click(screen.getByLabelText('ICU beds'))
    await next(user)

    await user.type(screen.getByLabelText('Latitude'), '18.5204')
    await user.type(screen.getByLabelText('Longitude'), '73.8567')
    await next(user)
    expect(screen.getByRole('alert')).toHaveTextContent('Confirm that this location is correct.')
    await user.click(screen.getByLabelText('I confirm this location is correct.'))
    await next(user)

    await user.click(await screen.findByLabelText(/Sunrise Hospital/))
    await next(user)
    expect(screen.getByLabelText('Phone number for this request')).toHaveValue('+91 98765 43210') // from profile
    await next(user)
    await reviewSettles()

    expect(screen.getByRole('heading', { name: /Review/ })).toBeInTheDocument()
    expect(screen.getByText('Sunrise Hospital')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Submit request' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/patient/requests/req-1'))
    const [payload, key] = vi.mocked(emergencyService.createEmergencyRequest).mock.calls[0]
    expect(payload).toMatchObject({
      request_type: 'icu_requirement',
      priority: 'high',
      description: 'Breathing difficulty',
      required_resources: ['icu_beds'],
      location: { latitude: 18.5204, longitude: 73.8567 },
      hospital_id: 'hospital-1',
      share_medical_info: false,
    })
    expect(payload).not.toHaveProperty('patient_id')
    expect(key).toMatch(/.{8,}/)
    // Confirmation never claims acceptance.
    expect(await screen.findByText(/It has not been accepted yet/)).toBeInTheDocument()
    expect(screen.getAllByText('Waiting for hospital review').length).toBeGreaterThan(0)
  })

  it('keeps the same idempotency key when a failed submission is retried', async () => {
    vi.mocked(emergencyService.createEmergencyRequest)
      .mockRejectedValueOnce(new ApiError('Cannot reach the HealthGrid API.', null, 'network_error'))
      .mockReturnValueOnce(new Promise(() => {}))
    const user = userEvent.setup()
    renderApp('/patient/emergency/new?hospital=hospital-1')
    await user.click(await screen.findByLabelText('General emergency'))
    await next(user)
    await user.click(screen.getByLabelText(/^Medium/))
    await next(user)
    await next(user)
    await user.type(screen.getByLabelText('Latitude'), '18.5')
    await user.type(screen.getByLabelText('Longitude'), '73.8')
    await user.click(screen.getByLabelText('I confirm this location is correct.'))
    await next(user)
    await next(user)
    await next(user)
    await reviewSettles()
    await user.click(screen.getByRole('button', { name: 'Submit request' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the HealthGrid API.')
    await user.click(screen.getByRole('button', { name: 'Submit request' }))
    const calls = vi.mocked(emergencyService.createEmergencyRequest).mock.calls
    expect(calls).toHaveLength(2)
    expect(calls[0][1]).toBe(calls[1][1])
    expect(calls[0][0].hospital_id).toBe('hospital-1') // preselected from the hospital page
  })
})

describe('Emergency request form double-click guard', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
    vi.mocked(discoveryService.searchHospitals).mockResolvedValue(page([]))
  })

  it('a double click on Next at the last step does not submit', async () => {
    const user = userEvent.setup()
    renderApp('/patient/emergency/new')
    await user.click(await screen.findByLabelText('General emergency'))
    await next(user)
    await user.click(screen.getByLabelText(/^Low/))
    await next(user)
    await next(user)
    await user.type(screen.getByLabelText('Latitude'), '18.5')
    await user.type(screen.getByLabelText('Longitude'), '73.8')
    await user.click(screen.getByLabelText('I confirm this location is correct.'))
    await next(user)
    await next(user)
    await user.dblClick(screen.getByRole('button', { name: 'Next' }))
    expect(screen.getByRole('heading', { name: /Review/ })).toBeInTheDocument()
    expect(emergencyService.createEmergencyRequest).not.toHaveBeenCalled()
  })
})

describe('Request tracking', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
  })

  it('lists requests by group', async () => {
    vi.mocked(emergencyService.listMyRequests).mockResolvedValue(page([makeRequestDetail()]))
    const user = userEvent.setup()
    renderApp('/patient/requests')
    expect(await screen.findByText('ER-261217-ABC234')).toBeInTheDocument()
    expect(emergencyService.listMyRequests).toHaveBeenLastCalledWith(expect.objectContaining({ group: 'active' }))
    await user.click(screen.getByRole('tab', { name: 'Closed' }))
    await waitFor(() =>
      expect(emergencyService.listMyRequests).toHaveBeenLastCalledWith(expect.objectContaining({ group: 'closed', page: 1 })),
    )
  })

  it('shows the timeline and cancels after confirmation', async () => {
    vi.mocked(emergencyService.getMyRequest).mockResolvedValue(makeRequestDetail())
    vi.mocked(emergencyService.cancelMyRequest).mockResolvedValue(
      makeRequestDetail({ status: 'cancelled', is_active: false, allowed_actions: [], cancellation_reason: 'Felt better' }),
    )
    const user = userEvent.setup()
    renderApp('/patient/requests/req-1')
    const timeline = await screen.findByRole('list', { name: 'Status history' })
    expect(within(timeline).getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByText('High (patient-reported)')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Cancel request' }))
    const dialog = screen.getByRole('dialog', { name: 'Cancel this request?' })
    await user.type(within(dialog).getByLabelText('Reason (optional)'), 'Felt better')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel request' }))
    expect(await screen.findByText('Felt better')).toBeInTheDocument()
    expect(emergencyService.cancelMyRequest).toHaveBeenCalledWith('req-1', 'Felt better')
    expect(screen.queryByRole('button', { name: 'Cancel request' })).not.toBeInTheDocument()
  })

  it('shows a decline reason and no cancel button for closed requests', async () => {
    vi.mocked(emergencyService.getMyRequest).mockResolvedValue(
      makeRequestDetail({ status: 'declined', is_active: false, allowed_actions: [], decline_reason: 'No ICU bed free.' }),
    )
    renderApp('/patient/requests/req-1')
    expect(await screen.findByText(/No ICU bed free\./)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel request' })).not.toBeInTheDocument()
  })
})

describe('Hospital incoming requests', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
  })

  it('lists incoming requests', async () => {
    vi.mocked(emergencyService.listHospitalRequests).mockResolvedValue(page([makeHospitalRequest()]))
    renderApp('/hospital/requests')
    expect(await screen.findByRole('heading', { name: 'ER-261217-ABC234' })).toBeInTheDocument()
    expect(screen.getByText('Critical (patient-reported)')).toBeInTheDocument()
    expect(screen.getByText(/Asha Verma · 3.4 km away/)).toBeInTheDocument()
  })

  it('accepts a request', async () => {
    vi.mocked(emergencyService.getHospitalRequest).mockResolvedValue(makeHospitalRequest())
    vi.mocked(emergencyService.acceptRequest).mockResolvedValue(
      makeHospitalRequest({ status: 'accepted', allowed_actions: ['complete'], hospital_note: 'Entrance B' }),
    )
    const user = userEvent.setup()
    renderApp('/hospital/requests/req-1')
    expect(await screen.findByText('Not shared by the patient')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Accept' }))
    const dialog = screen.getByRole('dialog', { name: 'Accept this request?' })
    await user.type(within(dialog).getByLabelText('Note for the patient (optional)'), 'Entrance B')
    await user.click(within(dialog).getByRole('button', { name: 'Accept' }))
    expect(await screen.findByText('Recorded: Accept.')).toBeInTheDocument()
    expect(emergencyService.acceptRequest).toHaveBeenCalledWith('req-1', 'Entrance B')
    expect(screen.getByRole('button', { name: 'Mark completed' })).toBeInTheDocument()
  })

  it('requires a reason to decline', async () => {
    vi.mocked(emergencyService.getHospitalRequest).mockResolvedValue(makeHospitalRequest())
    vi.mocked(emergencyService.declineRequest).mockResolvedValue(
      makeHospitalRequest({ status: 'declined', allowed_actions: [], decline_reason: 'No ICU bed free.' }),
    )
    const user = userEvent.setup()
    renderApp('/hospital/requests/req-1')
    await user.click(await screen.findByRole('button', { name: 'Decline' }))
    const dialog = screen.getByRole('dialog', { name: 'Decline this request?' })
    await user.click(within(dialog).getByRole('button', { name: 'Decline' }))
    expect(within(dialog).getByText('Enter at least 5 characters.')).toBeInTheDocument()
    expect(emergencyService.declineRequest).not.toHaveBeenCalled()
    await user.type(within(dialog).getByLabelText(/Reason/), 'No ICU bed free.')
    await user.click(within(dialog).getByRole('button', { name: 'Decline' }))
    expect(await screen.findByText('Recorded: Decline.')).toBeInTheDocument()
    expect(emergencyService.declineRequest).toHaveBeenCalledWith('req-1', 'No ICU bed free.')
  })
})
