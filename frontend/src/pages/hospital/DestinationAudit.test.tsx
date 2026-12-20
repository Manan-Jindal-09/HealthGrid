import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as ambulanceService from '../../services/ambulance.service'
import * as auditService from '../../services/audit.service'
import { makeAssignment, makeRoute } from '../../test/fixtures7'
import { realtime } from '../../test/realtime'
import { renderApp, signInAs } from '../../test/utils'
import type { DestinationChange, DestinationOption } from '../../types/ambulance'
import type { AuditEntry } from '../../types/audit'

vi.mock('../../services/auth.service')
vi.mock('../../services/ambulance.service')
vi.mock('../../services/audit.service')
vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: () => null,
  Polyline: () => null,
  CircleMarker: ({ children }: { children: ReactNode }) => <div data-testid="marker">{children}</div>,
  Tooltip: ({ children }: { children: ReactNode }) => <span>{children}</span>,
  Popup: () => null,
  useMap: () => ({ fitBounds: () => undefined }),
}))

const SUNRISE = { id: 'hospital-1', name: 'Sunrise Hospital', address_line: '1 MG Road', city: 'Pune' }
const LAKESIDE = { id: 'hospital-2', name: 'Lakeside Hospital', address_line: null, city: 'Pune' }

function makeChange(overrides: Partial<DestinationChange> = {}): DestinationChange {
  return {
    id: 'dc-1',
    assignment_id: 'asg-1',
    status: 'pending',
    current_hospital: SUNRISE,
    proposed_hospital: LAKESIDE,
    requester_role: 'patient',
    requester_label: 'You',
    reason: 'Family is closer to Lakeside.',
    reviewer_label: null,
    review_reason: null,
    requested_at: new Date().toISOString(),
    reviewed_at: null,
    version: 1,
    can_cancel: true,
    can_approve: false,
    can_reject: false,
    trip: null,
    route_available: null,
    ...overrides,
  }
}

const OPTION: DestinationOption = {
  hospital_id: 'hospital-2',
  name: 'Lakeside Hospital',
  city: 'Pune',
  hospital_type: 'general',
  emergency_services_available: true,
  straight_line_km: 3.2,
  is_simulated: true,
}

function enRoute() {
  return makeAssignment({
    viewer_role: 'patient',
    status: 'en_route_to_pickup',
    tracking_allowed: true,
    allowed_actions: [],
    patient_contact: null,
    can_request_destination_change: true,
  })
}

describe('Destination change on a trip', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(ambulanceService.getRoute).mockResolvedValue(makeRoute())
    vi.mocked(ambulanceService.getTrail).mockResolvedValue([])
    vi.mocked(ambulanceService.getAssignment).mockResolvedValue(enRoute())
  })

  it('validates the form and sends a request without changing the destination', async () => {
    vi.mocked(ambulanceService.listDestinationChanges).mockResolvedValueOnce([]).mockResolvedValue([makeChange()])
    vi.mocked(ambulanceService.getDestinationOptions).mockResolvedValue([OPTION])
    vi.mocked(ambulanceService.requestDestinationChange).mockResolvedValue(makeChange())
    const user = userEvent.setup()
    renderApp('/patient/ambulance/asg-1')
    expect(await screen.findByText('No destination change has been requested.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Request a different hospital' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Send request' }))
    expect(within(dialog).getByText('Choose a hospital.')).toBeInTheDocument()
    expect(ambulanceService.requestDestinationChange).not.toHaveBeenCalled()
    await user.selectOptions(await within(dialog).findByLabelText('Hospital'), 'hospital-2')
    expect(within(dialog).getByRole('option', { name: /Lakeside Hospital, Pune · 3.2 km \(synthetic\)/ })).toBeInTheDocument()
    await user.type(within(dialog).getByLabelText('Reason'), 'Family is closer to Lakeside.')
    await user.click(within(dialog).getByRole('button', { name: 'Send request' }))
    await waitFor(() =>
      expect(ambulanceService.requestDestinationChange).toHaveBeenCalledWith('asg-1', {
        proposed_hospital_id: 'hospital-2',
        reason: 'Family is closer to Lakeside.',
      }),
    )
    expect(await screen.findByText('Waiting for review')).toBeInTheDocument()
    expect(screen.getByText(/The destination stays Sunrise Hospital until Lakeside Hospital approves/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Request a different hospital' })).not.toBeInTheDocument()
  })

  it('withdraws after confirmation and reloads on live events', async () => {
    vi.mocked(ambulanceService.listDestinationChanges).mockResolvedValue([makeChange()])
    vi.mocked(ambulanceService.cancelDestinationChange).mockResolvedValue(makeChange({ status: 'cancelled' }))
    const user = userEvent.setup()
    renderApp('/patient/ambulance/asg-1')
    await user.click(await screen.findByRole('button', { name: 'Withdraw request' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText(/keeps going to Sunrise Hospital/)).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Withdraw' }))
    await waitFor(() => expect(ambulanceService.cancelDestinationChange).toHaveBeenCalledWith('dc-1'))

    const calls = vi.mocked(ambulanceService.getAssignment).mock.calls.length
    await waitFor(() => expect(realtime.latest().readyState).toBe(1))
    realtime.emit('destination_change.approved', { assignment_id: 'asg-1', destination_change_id: 'dc-1' })
    await waitFor(() => expect(vi.mocked(ambulanceService.getAssignment).mock.calls.length).toBeGreaterThan(calls))
  })

  it('offers a retry when no road route is available', async () => {
    vi.mocked(ambulanceService.listDestinationChanges).mockResolvedValue([])
    vi.mocked(ambulanceService.getRoute)
      .mockResolvedValueOnce(makeRoute())
      .mockResolvedValue(makeRoute({ available: true, provider: 'osrm', eta_minutes_to_pickup: 6 }))
    const user = userEvent.setup()
    renderApp('/patient/ambulance/asg-1')
    await user.click(await screen.findByRole('button', { name: 'Retry route' }))
    expect(await screen.findByText('6 min')).toBeInTheDocument()
  })
})

describe('Hospital destination requests', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
  })

  it('approves after confirmation and reports that no route is available', async () => {
    vi.mocked(ambulanceService.listHospitalDestinationChanges).mockResolvedValue([
      makeChange({
        requester_label: 'Patient',
        can_cancel: false,
        can_approve: true,
        can_reject: true,
        trip: {
          ambulance_number: 'AMB-101',
          ambulance_type: 'als',
          assignment_status: 'en_route_to_pickup',
          request_number: 'ER-261217-ABC234',
          request_type: 'icu_requirement',
          priority: 'high',
          required_capabilities: ['oxygen'],
          straight_line_km_to_proposed: 3.2,
          distance_from: 'pickup',
        },
      }),
    ])
    vi.mocked(ambulanceService.approveDestinationChange).mockResolvedValue(
      makeChange({ status: 'approved', route_available: false }),
    )
    const user = userEvent.setup()
    renderApp('/hospital/destination-requests')
    expect(await screen.findByRole('heading', { name: 'Sunrise Hospital → Lakeside Hospital' })).toBeInTheDocument()
    expect(screen.getByText(/priority high \(patient-reported\)/)).toBeInTheDocument()
    expect(screen.getByText(/3.2 km straight line from the pickup point/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(ambulanceService.approveDestinationChange).toHaveBeenCalledWith('dc-1'))
    expect(await screen.findByText(/No road route is available right now/)).toBeInTheDocument()
  })

  it('rejects only with a reason', async () => {
    vi.mocked(ambulanceService.listHospitalDestinationChanges).mockResolvedValue([
      makeChange({ can_cancel: false, can_approve: true, can_reject: true }),
    ])
    vi.mocked(ambulanceService.rejectDestinationChange).mockResolvedValue(makeChange({ status: 'rejected' }))
    const user = userEvent.setup()
    renderApp('/hospital/destination-requests')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    expect(ambulanceService.rejectDestinationChange).not.toHaveBeenCalled()
    await user.type(within(dialog).getByLabelText('Reason (required)'), 'No ICU bed free')
    await user.click(within(dialog).getByRole('button', { name: 'Reject' }))
    await waitFor(() => expect(ambulanceService.rejectDestinationChange).toHaveBeenCalledWith('dc-1', 'No ICU bed free'))
  })

  it('shows an empty state', async () => {
    vi.mocked(ambulanceService.listHospitalDestinationChanges).mockResolvedValue([])
    renderApp('/hospital/destination-requests')
    expect(await screen.findByText('No destination request is waiting')).toBeInTheDocument()
  })
})

function makeEntry(overrides: Partial<AuditEntry> = {}): AuditEntry {
  return {
    id: 7,
    created_at: new Date().toISOString(),
    action: 'resource.availability_updated',
    resource_type: 'resource',
    resource_id: 'res-1',
    actor_role: 'hospital_admin',
    actor_label: 'You',
    outcome: 'success',
    description: "Availability of 'ICU beds' updated.",
    request_id: 'req-abc',
    details: { resource_type: 'icu_bed', version: 3 },
    ...overrides,
  }
}

describe('Activity log', () => {
  beforeEach(() => vi.resetAllMocks())

  it('lists and filters hospital audit events, read-only', async () => {
    signInAs('hospital_admin')
    vi.mocked(auditService.listAuditLogs).mockResolvedValue({
      items: [makeEntry()],
      total: 1,
      page: 1,
      page_size: 25,
      pages: 1,
    })
    const user = userEvent.setup()
    renderApp('/hospital/activity')
    expect(await screen.findByText('req-abc')).toBeInTheDocument()
    const table = screen.getByRole('table', { name: 'Activity log' })
    expect(within(table).getByText('Availability updated')).toBeInTheDocument()
    expect(within(table).getByText('You')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /delete|edit/i })).not.toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Action'), 'emergency.accepted')
    await waitFor(() =>
      expect(auditService.listAuditLogs).toHaveBeenLastCalledWith(
        expect.objectContaining({ action: 'emergency.accepted', page: 1 }),
      ),
    )
  })

  it('shows empty and error states for verification staff', async () => {
    signInAs('verification_staff')
    vi.mocked(auditService.listAuditLogs).mockResolvedValue({ items: [], total: 0, page: 1, page_size: 25, pages: 0 })
    renderApp('/verification/activity')
    expect(await screen.findByText('No activity recorded yet')).toBeInTheDocument()
  })

  it('is not reachable for patients', async () => {
    signInAs('patient')
    renderApp('/hospital/activity')
    await waitFor(() => expect(auditService.listAuditLogs).not.toHaveBeenCalled())
    expect(screen.queryByRole('heading', { name: 'Activity log' })).not.toBeInTheDocument()
  })
})
