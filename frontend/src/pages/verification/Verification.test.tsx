import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as verificationService from '../../services/verification.service'
import { makeHospital, makeResource, page } from '../../test/fixtures'
import { renderApp, signInAs } from '../../test/utils'
import type { VerificationHospitalDetail } from '../../types/hospital'

vi.mock('../../services/auth.service')
vi.mock('../../services/verification.service')

function detail(overrides: Partial<VerificationHospitalDetail> = {}): VerificationHospitalDetail {
  return {
    ...makeHospital({ verification_status: 'under_review', verified_at: null }),
    administrators: [
      { id: 'u1', full_name: 'Asha Kulkarni', email: 'asha@sunrise.example', phone: null, is_active: true, created_at: '2026-12-16T08:00:00Z' },
    ],
    allowed_actions: ['approve', 'reject', 'request_changes'],
    ...overrides,
  }
}

describe('Verification staff area', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('verification_staff')
    vi.mocked(verificationService.getHospitalReviewHistory).mockResolvedValue([])
  })

  it('lists the open hospital queue and opens a registration', async () => {
    vi.mocked(verificationService.listHospitalQueue).mockResolvedValue(
      page([
        {
          id: 'hospital-1', name: 'Sunrise Hospital', registration_number: 'MH-PUNE-2026-0001',
          hospital_type: 'multispecialty_hospital', ownership_type: 'private', city: 'Pune', state: 'Maharashtra',
          verification_status: 'pending', submitted_at: '2026-12-16T08:00:00Z', verified_at: null, is_simulated: true,
        },
      ]),
    )
    vi.mocked(verificationService.getHospitalForReview).mockResolvedValue(detail())
    const user = userEvent.setup()
    const { router } = renderApp('/verification')
    expect(await screen.findByRole('heading', { name: 'Sunrise Hospital' })).toBeInTheDocument()
    expect(screen.getByText('Synthetic demo data')).toBeInTheDocument()
    expect(verificationService.listHospitalQueue).toHaveBeenCalledWith(
      expect.objectContaining({ status: ['pending', 'under_review'] }),
    )
    await user.click(screen.getByRole('link', { name: 'Review Sunrise Hospital' }))
    // Lazy route: navigation completes once the page module has loaded.
    await waitFor(() => expect(router.state.location.pathname).toBe('/verification/hospitals/hospital-1'))
    expect(await screen.findByText(/asha@sunrise\.example/)).toBeInTheDocument()
  })

  it('requires a reason of at least 10 characters to reject', async () => {
    vi.mocked(verificationService.getHospitalForReview).mockResolvedValue(detail())
    vi.mocked(verificationService.reviewHospital).mockResolvedValue(
      detail({ verification_status: 'rejected', allowed_actions: [], rejection_reason: 'Licence number not found.' }),
    )
    const user = userEvent.setup()
    renderApp('/verification/hospitals/hospital-1')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog', { name: 'Reject this registration?' })
    await user.type(within(dialog).getByLabelText(/Reason for rejection/), 'Too short')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    expect(within(dialog).getByText('Enter at least 10 characters.')).toBeInTheDocument()
    expect(verificationService.reviewHospital).not.toHaveBeenCalled()

    await user.type(within(dialog).getByLabelText(/Reason for rejection/), ' - licence number not found.')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    expect(await screen.findByText('Decision recorded: Reject.')).toBeInTheDocument()
    expect(verificationService.reviewHospital).toHaveBeenCalledWith('hospital-1', {
      action: 'reject',
      rejection_reason: 'Too short - licence number not found.',
    })
    expect(screen.getByText(/No decision is possible/)).toBeInTheDocument()
  })

  it('approves without notes', async () => {
    vi.mocked(verificationService.getHospitalForReview).mockResolvedValue(detail())
    vi.mocked(verificationService.reviewHospital).mockResolvedValue(detail({ verification_status: 'approved', allowed_actions: [] }))
    const user = userEvent.setup()
    renderApp('/verification/hospitals/hospital-1')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('Decision recorded: Approve.')).toBeInTheDocument()
    expect(verificationService.reviewHospital).toHaveBeenCalledWith('hospital-1', { action: 'approve' })
  })

  it('verifies a resource quoting the reviewed version', async () => {
    const resource = makeResource({ verification_status: 'pending_verification', version: 5 })
    vi.mocked(verificationService.getResourceForReview).mockResolvedValue({
      hospital_id: 'hospital-1', hospital_name: 'Sunrise Hospital', hospital_city: 'Pune',
      hospital_verification_status: 'approved', resource, reviews: [], allowed_decisions: ['verify', 'dispute'],
    })
    vi.mocked(verificationService.reviewResource).mockResolvedValue({
      hospital_id: 'hospital-1', hospital_name: 'Sunrise Hospital', hospital_city: 'Pune',
      hospital_verification_status: 'approved', resource: { ...resource, verification_status: 'verified' },
      reviews: [], allowed_decisions: ['dispute'],
    })
    const user = userEvent.setup()
    renderApp('/verification/resources/resource-icu')
    expect(await screen.findByText('Submitted values (version 5)')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Mark verified' }))
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Mark verified' }))
    expect(await screen.findByText('Resource marked verified.')).toBeInTheDocument()
    expect(verificationService.reviewResource).toHaveBeenCalledWith('resource-icu', { decision: 'verify', version: 5 })
  })
})
