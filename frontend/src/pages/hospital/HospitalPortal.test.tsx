import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as hospitalsService from '../../services/hospitals.service'
import * as resourcesService from '../../services/resources.service'
import { makeHospital, makeSummary } from '../../test/fixtures'
import { renderApp, signInAs } from '../../test/utils'

vi.mock('../../services/auth.service')
vi.mock('../../services/hospitals.service')
vi.mock('../../services/resources.service')

describe('Hospital dashboard', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
  })

  it('shows real counts, availability, stale warnings and recent changes', async () => {
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(makeHospital())
    vi.mocked(resourcesService.getResourceSummary).mockResolvedValue(makeSummary())
    renderApp('/hospital/dashboard')

    expect(await screen.findByRole('heading', { level: 1, name: 'Sunrise Hospital' })).toBeInTheDocument()
    expect(screen.getByText('Approved')).toBeInTheDocument()
    const overview = screen.getByRole('region', { name: 'Overview' })
    expect(within(overview).getByText('3')).toBeInTheDocument() // departments
    expect(within(overview).getByText('7')).toBeInTheDocument() // specialists

    const availability = screen.getByRole('region', { name: 'Key availability' })
    expect(within(availability).getByText('ICU beds')).toBeInTheDocument()
    expect(within(availability).getByText('23')).toBeInTheDocument() // general beds available
    expect(within(availability).getByText('Not reported yet')).toBeInTheDocument() // ventilators

    const needsUpdate = screen.getByRole('region', { name: 'Needs an update' })
    expect(within(needsUpdate).getByText('General ward beds')).toBeInTheDocument()
    expect(within(needsUpdate).getByText('Stale')).toBeInTheDocument()
    expect(screen.getByText('ICU beds: Availability updated')).toBeInTheDocument()
  })

  it('explains a pending hospital and shows empty states', async () => {
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(
      makeHospital({ verification_status: 'pending', department_count: 0, specialist_count: 0 }),
    )
    vi.mocked(resourcesService.getResourceSummary).mockResolvedValue(
      makeSummary({ active_resource_count: 0, needs_update: [], recent_changes: [], last_resource_update_at: null }),
    )
    renderApp('/hospital/dashboard')

    expect(await screen.findByText('Waiting for verification')).toBeInTheDocument()
    expect(screen.getByText(/No resources yet/)).toBeInTheDocument()
    expect(screen.getByText('No changes recorded yet.')).toBeInTheDocument()
    expect(screen.getByText(/Last resource update: Never/)).toBeInTheDocument()
  })

  it('shows an error state with retry when the API fails', async () => {
    vi.mocked(hospitalsService.getMyHospital).mockRejectedValue(
      new ApiError('Cannot reach the HealthGrid API.', null, 'network_error'),
    )
    vi.mocked(resourcesService.getResourceSummary).mockResolvedValue(makeSummary())
    renderApp('/hospital/dashboard')

    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the HealthGrid API.')
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(makeHospital())
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Sunrise Hospital' })).toBeInTheDocument()
  })

  it('shows a loading state first', () => {
    vi.mocked(hospitalsService.getMyHospital).mockReturnValue(new Promise(() => {}))
    vi.mocked(resourcesService.getResourceSummary).mockReturnValue(new Promise(() => {}))
    renderApp('/hospital/dashboard')
    // The session check and then the page itself both use role="status".
    expect(screen.getByRole('status')).toBeInTheDocument()
  })

  it('has a mobile section menu that opens and closes', async () => {
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(makeHospital())
    vi.mocked(resourcesService.getResourceSummary).mockResolvedValue(makeSummary())
    const user = userEvent.setup()
    const { router } = renderApp('/hospital/dashboard')
    const toggle = await screen.findByRole('button', { name: /Hospital Portal · Dashboard/ })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    const menu = screen.getByRole('navigation', { name: 'Hospital Portal sections' })
    await user.click(within(menu).getByRole('link', { name: 'Resource history' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/hospital/resources/history'))
    expect(screen.queryByRole('navigation', { name: 'Hospital Portal sections' })).not.toBeInTheDocument()
  })
})

describe('Hospital verification and profile', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
  })

  it('shows requested changes, the timeline, and resubmits', async () => {
    const hospital = makeHospital({
      verification_status: 'changes_requested',
      verification_notes: 'Use the name printed on the licence.',
      identity_editable: true,
    })
    vi.mocked(hospitalsService.getMyVerification).mockResolvedValue({
      hospital,
      next_step: 'Update your hospital profile, then resubmit it for verification.',
      history: [
        { id: 1, action: 'submitted', previous_status: null, new_status: 'pending', review_notes: null, rejection_reason: null, actor_role: 'hospital_admin', actor_name: 'Asha Kulkarni', created_at: '2026-12-16T08:00:00Z' },
        { id: 2, action: 'review_started', previous_status: 'pending', new_status: 'under_review', review_notes: null, rejection_reason: null, actor_role: 'verification_staff', actor_name: null, created_at: '2026-12-16T09:00:00Z' },
        { id: 3, action: 'changes_requested', previous_status: 'under_review', new_status: 'changes_requested', review_notes: 'Use the name printed on the licence.', rejection_reason: null, actor_role: 'verification_staff', actor_name: null, created_at: '2026-12-16T10:00:00Z' },
      ],
    })
    vi.mocked(hospitalsService.resubmitMyHospital).mockResolvedValue({ ...hospital, verification_status: 'pending' })
    const user = userEvent.setup()
    renderApp('/hospital/verification')

    expect(await screen.findByText('Registration submitted')).toBeInTheDocument()
    // Reviewer names are hidden from hospitals: staff steps show the role instead.
    expect(screen.getAllByText(/HealthGrid verification staff · Status/).length).toBe(2)
    expect(screen.getAllByText('Use the name printed on the licence.').length).toBeGreaterThan(0)
    expect(screen.getByText('MH-PUNE-2026-0001')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Resubmit for verification' }))
    const dialog = screen.getByRole('dialog', { name: 'Resubmit for verification?' })
    await user.type(within(dialog).getByLabelText(/Message to the reviewer/), 'Name corrected')
    await user.click(within(dialog).getByRole('button', { name: 'Resubmit' }))
    expect(await screen.findByText(/back in the verification queue/)).toBeInTheDocument()
    expect(hospitalsService.resubmitMyHospital).toHaveBeenCalledWith('Name corrected')
  })

  it('locks verified identity fields and sends only changed fields', async () => {
    const hospital = makeHospital()
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(hospital)
    vi.mocked(hospitalsService.updateMyHospital).mockResolvedValue({ ...hospital, phone: '+91 20 5555 0000' })
    const user = userEvent.setup()
    renderApp('/hospital/profile')

    const name = await screen.findByLabelText('Hospital name')
    expect(name).toBeDisabled()
    expect(screen.getByLabelText('Hospital type')).toBeDisabled()
    expect(screen.queryByLabelText('Registration / licence number')).not.toBeInTheDocument()
    const phone = screen.getByLabelText('Main phone')
    await user.clear(phone)
    await user.type(phone, '+91 20 5555 0000')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))

    expect(await screen.findByText('Hospital profile saved.')).toBeInTheDocument()
    expect(hospitalsService.updateMyHospital).toHaveBeenCalledWith({ phone: '+91 20 5555 0000' })
  })

  it('disables editing while the hospital is under review', async () => {
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(
      makeHospital({ verification_status: 'under_review', profile_editable: false }),
    )
    renderApp('/hospital/profile')
    expect(await screen.findByText('Editing is paused while your hospital is under review.')).toBeInTheDocument()
    expect(screen.getByLabelText('Main phone')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Save changes' })).not.toBeInTheDocument()
  })
})
