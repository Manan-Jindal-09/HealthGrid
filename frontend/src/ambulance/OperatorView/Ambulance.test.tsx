import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import * as ambulanceService from '../../services/ambulance.service'
import * as emergencyService from '../../services/emergency.service'
import { makeHospitalRequest, makeRequestDetail } from '../../test/fixtures4'
import {
  makeAmbulance,
  makeAssignment,
  makeEligible,
  makeFix,
  makeFleetOperator,
  makeOperatorProfile,
  makeRoute,
  makeSummary,
} from '../../test/fixtures7'
import { realtime } from '../../test/realtime'
import { renderApp, signInAs } from '../../test/utils'

vi.mock('../../services/auth.service')
vi.mock('../../services/ambulance.service')
vi.mock('../../services/emergency.service')
vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: () => null,
  Polyline: () => null,
  CircleMarker: ({ children }: { children: ReactNode }) => <div data-testid="marker">{children}</div>,
  Tooltip: ({ children }: { children: ReactNode }) => <span>{children}</span>,
  Popup: () => null,
  useMap: () => ({ fitBounds: () => undefined }),
}))

/** Controlled GPS test harness: the test decides when the "device" reports a position. */
function installGeolocation() {
  let success: ((position: GeolocationPosition) => void) | null = null
  const clearWatch = vi.fn()
  const watchPosition = vi.fn((ok: (position: GeolocationPosition) => void) => {
    success = ok
    return 7
  })
  Object.defineProperty(navigator, 'geolocation', {
    configurable: true,
    value: { watchPosition, clearWatch, getCurrentPosition: vi.fn() },
  })
  return {
    watchPosition,
    clearWatch,
    report(latitude: number, longitude: number, accuracy = 10) {
      success?.({
        coords: { latitude, longitude, accuracy, heading: null, speed: null, altitude: null, altitudeAccuracy: null },
        timestamp: Date.now(),
      } as GeolocationPosition)
    },
  }
}

describe('Operator view', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('ambulance_operator')
    vi.mocked(ambulanceService.getRoute).mockResolvedValue(makeRoute())
    vi.mocked(ambulanceService.getTrail).mockResolvedValue([])
  })

  it('shows the dashboard and toggles duty', async () => {
    vi.mocked(ambulanceService.getOperatorProfile).mockResolvedValue(makeOperatorProfile())
    vi.mocked(ambulanceService.listOperatorAssignments).mockResolvedValue([])
    vi.mocked(ambulanceService.setDuty).mockResolvedValue(makeOperatorProfile({ status: 'available' }))
    const user = userEvent.setup()
    renderApp('/operator/dashboard')
    expect(await screen.findByRole('heading', { name: 'Hello, Ravi Driver' })).toBeInTheDocument()
    expect(screen.getByText('No active assignment')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Go on duty' }))
    expect(ambulanceService.setDuty).toHaveBeenCalledWith(true)
    expect(await screen.findByRole('button', { name: 'Go off duty' })).toBeInTheDocument()
  })

  it('lists an active assignment from a live event', async () => {
    vi.mocked(ambulanceService.getOperatorProfile).mockResolvedValue(makeOperatorProfile({ status: 'available' }))
    vi.mocked(ambulanceService.listOperatorAssignments).mockResolvedValueOnce([]).mockResolvedValue([makeSummary()])
    renderApp('/operator/dashboard')
    expect(await screen.findByText('No active assignment')).toBeInTheDocument()
    await waitFor(() => expect(realtime.latest().readyState).toBe(1))
    realtime.emit('ambulance.assignment_created', { assignment_id: 'asg-1', status: 'pending_operator_acceptance' })
    expect(await screen.findByText(/ER-261217-ABC234 · Ambulance AMB-101/)).toBeInTheDocument()
  })

  it('declines only with a reason', async () => {
    vi.mocked(ambulanceService.getAssignment).mockResolvedValue(makeAssignment())
    vi.mocked(ambulanceService.assignmentAction).mockResolvedValue(
      makeAssignment({ status: 'rejected', is_active: false, allowed_actions: [], rejection_reason: 'Vehicle fault' }),
    )
    const user = userEvent.setup()
    renderApp('/operator/assignments/asg-1')
    expect(await screen.findByText(/Asha Verma/)).toBeInTheDocument()
    expect(screen.getByText(/patient-reported, not a clinical assessment/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Decline assignment' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Decline assignment' }))
    expect(ambulanceService.assignmentAction).not.toHaveBeenCalled()
    await user.type(within(dialog).getByLabelText('Reason (required)'), 'Vehicle fault')
    await user.click(within(dialog).getByRole('button', { name: 'Decline assignment' }))
    await waitFor(() => expect(ambulanceService.assignmentAction).toHaveBeenCalledWith('asg-1', 'reject', 'Vehicle fault'))
    expect(await screen.findByText('The crew declined this assignment')).toBeInTheDocument()
  })

  describe('location sharing', () => {
    let gps: ReturnType<typeof installGeolocation>
    beforeEach(() => {
      gps = installGeolocation()
    })
    afterEach(() => {
      Object.defineProperty(navigator, 'geolocation', { configurable: true, value: undefined })
    })

    it('never reads GPS before the operator starts sharing, then sends fixes', async () => {
      vi.mocked(ambulanceService.getAssignment).mockResolvedValue(
        makeAssignment({ status: 'accepted', tracking_allowed: true, allowed_actions: ['start'] }),
      )
      vi.mocked(ambulanceService.sendLocation).mockResolvedValue({
        accepted: true,
        reason: null,
        server_received_at: new Date().toISOString(),
        next_interval_seconds: 5,
      })
      const user = userEvent.setup()
      renderApp('/operator/assignments/asg-1')
      await user.click(await screen.findByRole('button', { name: 'Start sharing location' }))
      expect(gps.watchPosition).toHaveBeenCalledTimes(1)
      gps.report(18.521, 73.857, 9)
      await waitFor(() => expect(ambulanceService.sendLocation).toHaveBeenCalledTimes(1))
      const [id, payload] = vi.mocked(ambulanceService.sendLocation).mock.calls[0]
      expect(id).toBe('asg-1')
      expect(payload).toMatchObject({ latitude: 18.521, longitude: 73.857, accuracy_meters: 9 })
      expect(await screen.findByText('Sharing your location')).toBeInTheDocument()
      await user.click(screen.getByRole('button', { name: 'Stop sharing' }))
      expect(gps.clearWatch).toHaveBeenCalledWith(7)
    })

    it('offers no sharing before the assignment is accepted', async () => {
      vi.mocked(ambulanceService.getAssignment).mockResolvedValue(makeAssignment())
      renderApp('/operator/assignments/asg-1')
      expect(await screen.findByText(/available only on an accepted, active assignment/)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Start sharing location' })).not.toBeInTheDocument()
      expect(gps.watchPosition).not.toHaveBeenCalled()
    })

    it('stops the GPS watch when the trip is completed', async () => {
      vi.mocked(ambulanceService.getAssignment)
        .mockResolvedValueOnce(
          makeAssignment({ status: 'en_route_to_hospital', tracking_allowed: true, allowed_actions: ['arrive_hospital'] }),
        )
        .mockResolvedValue(makeAssignment({ status: 'completed', is_active: false, tracking_allowed: false, allowed_actions: [] }))
      const user = userEvent.setup()
      renderApp('/operator/assignments/asg-1')
      await user.click(await screen.findByRole('button', { name: 'Start sharing location' }))
      await waitFor(() => expect(realtime.latest().readyState).toBe(1))
      realtime.emit('ambulance.trip_completed', { assignment_id: 'asg-1', status: 'completed' })
      expect(await screen.findByText('Tracking has ended for this trip.')).toBeInTheDocument()
      expect(gps.clearWatch).toHaveBeenCalledWith(7)
    })
  })
})

describe('Hospital ambulance coordination', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
    vi.mocked(ambulanceService.getRoute).mockResolvedValue(makeRoute())
    vi.mocked(ambulanceService.getTrail).mockResolvedValue([])
  })

  it('registers an ambulance', async () => {
    vi.mocked(ambulanceService.listFleet).mockResolvedValueOnce([]).mockResolvedValue([makeAmbulance()])
    vi.mocked(ambulanceService.listFleetOperators).mockResolvedValue([makeFleetOperator()])
    vi.mocked(ambulanceService.createAmbulance).mockResolvedValue(makeAmbulance())
    const user = userEvent.setup()
    renderApp('/hospital/ambulances')
    expect(await screen.findByText('No ambulances registered')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Register ambulance' }))
    const dialog = screen.getByRole('dialog', { name: 'Register an ambulance' })
    await user.type(within(dialog).getByLabelText(/Ambulance number/), 'AMB-101')
    await user.type(within(dialog).getByLabelText(/Vehicle registration number/), 'MH12 AB 1234')
    await user.selectOptions(within(dialog).getByLabelText('Type'), 'als')
    await user.click(within(dialog).getByLabelText('Oxygen support'))
    await user.click(within(dialog).getByRole('button', { name: 'Register ambulance' }))
    await waitFor(() =>
      expect(ambulanceService.createAmbulance).toHaveBeenCalledWith({
        ambulance_number: 'AMB-101',
        vehicle_registration_number: 'MH12 AB 1234',
        ambulance_type: 'als',
        capacity: 1,
        capabilities: ['oxygen'],
      }),
    )
    expect(await screen.findByRole('heading', { name: 'AMB-101' })).toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Crew (operator)' })).toHaveDisplayValue('Ravi Driver')
  })

  it('dispatches only an eligible ambulance from an accepted request', async () => {
    vi.mocked(emergencyService.getHospitalRequest).mockResolvedValue(
      makeHospitalRequest({
        status: 'accepted',
        allowed_actions: ['complete'],
        ambulance: { requested_at: new Date().toISOString(), assignment_id: null, assignment_status: null },
      }),
    )
    vi.mocked(ambulanceService.getEligibleAmbulances).mockResolvedValue(makeEligible())
    vi.mocked(ambulanceService.dispatchAmbulance).mockResolvedValue(makeAssignment({ viewer_role: 'hospital_admin' }))
    const user = userEvent.setup()
    renderApp('/hospital/requests/req-1')
    expect(await screen.findByText('The patient asked for an ambulance')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Dispatch an ambulance' }))
    const unavailable = await screen.findByRole('radio', { name: /AMB-102/ })
    expect(unavailable).toBeDisabled()
    expect(screen.getByText(/Not available: Out of service./)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Dispatch selected ambulance' })).toBeDisabled()
    await user.click(screen.getByRole('radio', { name: /AMB-101/ }))
    await user.click(screen.getByRole('button', { name: 'Dispatch selected ambulance' }))
    await waitFor(() =>
      expect(ambulanceService.dispatchAmbulance).toHaveBeenCalledWith('req-1', {
        ambulance_id: 'amb-1',
        required_capabilities: [],
        note: undefined,
      }),
    )
  })

  it('offers no dispatch before the request is accepted', async () => {
    vi.mocked(emergencyService.getHospitalRequest).mockResolvedValue(
      makeHospitalRequest({ ambulance: { requested_at: new Date().toISOString(), assignment_id: null, assignment_status: null } }),
    )
    renderApp('/hospital/requests/req-1')
    expect(await screen.findByText('An ambulance can be dispatched after you accept the request.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Dispatch an ambulance' })).not.toBeInTheDocument()
  })

  it('shows a trip with an honest route note and cancels with a reason', async () => {
    vi.mocked(ambulanceService.getAssignment).mockResolvedValue(
      makeAssignment({ viewer_role: 'hospital_admin', status: 'accepted', allowed_actions: ['cancel'] }),
    )
    vi.mocked(ambulanceService.assignmentAction).mockResolvedValue(
      makeAssignment({ viewer_role: 'hospital_admin', status: 'cancelled', is_active: false, allowed_actions: [], cancellation_reason: 'Patient self-transported' }),
    )
    const user = userEvent.setup()
    renderApp('/hospital/ambulances/assignments/asg-1')
    expect(await screen.findByText(/no travel time estimate/)).toBeInTheDocument()
    expect(screen.queryByText(/min to the/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cancel assignment' }))
    const dialog = screen.getByRole('dialog')
    await user.type(within(dialog).getByLabelText('Reason (required)'), 'Patient self-transported')
    await user.click(within(dialog).getByRole('button', { name: 'Cancel assignment' }))
    await waitFor(() =>
      expect(ambulanceService.assignmentAction).toHaveBeenCalledWith('asg-1', 'cancel', 'Patient self-transported'),
    )
    expect(await screen.findByText('This trip was cancelled')).toBeInTheDocument()
  })
})

describe('Patient ambulance tracking', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(ambulanceService.getTrail).mockResolvedValue([])
  })

  it('asks the hospital for an ambulance without promising one', async () => {
    vi.mocked(emergencyService.getMyRequest)
      .mockResolvedValueOnce(makeRequestDetail({ status: 'pending_hospital_review' }))
      .mockResolvedValue(
        makeRequestDetail({
          status: 'pending_hospital_review',
          ambulance: { requested_at: new Date().toISOString(), assignment_id: null, assignment_status: null },
        }),
      )
    vi.mocked(ambulanceService.requestAmbulance).mockResolvedValue({
      request_id: 'req-1',
      ambulance_requested_at: new Date().toISOString(),
      can_request: false,
      assignment: null,
    })
    const user = userEvent.setup()
    renderApp('/patient/requests/req-1')
    await user.click(await screen.findByRole('button', { name: 'Ask for an ambulance' }))
    const dialog = screen.getByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Ask for an ambulance' }))
    await waitFor(() => expect(ambulanceService.requestAmbulance).toHaveBeenCalledWith('req-1'))
    expect(await screen.findByText(/The hospital decides whether it can send one/)).toBeInTheDocument()
  })

  it('moves the ambulance on live GPS events and ignores older ones', async () => {
    vi.mocked(ambulanceService.getAssignment).mockResolvedValue(
      makeAssignment({
        viewer_role: 'patient',
        status: 'en_route_to_pickup',
        tracking_allowed: true,
        allowed_actions: [],
        patient_contact: null,
        last_location: makeFix({ received_at: new Date(Date.now() - 600_000).toISOString(), is_stale: true }),
      }),
    )
    vi.mocked(ambulanceService.getRoute).mockResolvedValue(
      makeRoute({ available: true, provider: 'osrm', eta_minutes_to_pickup: 7, note: 'Estimated by road routing without live traffic.' }),
    )
    renderApp('/patient/ambulance/asg-1')
    expect(await screen.findByText('Location is temporarily unavailable')).toBeInTheDocument()
    expect(screen.getByText(/Showing the last reported position/)).toBeInTheDocument()
    expect(screen.getByText('7 min')).toBeInTheDocument()
    expect(screen.getByText('Estimated by road routing without live traffic.')).toBeInTheDocument()

    await waitFor(() => expect(realtime.latest().readyState).toBe(1))
    const fresh = new Date().toISOString()
    realtime.emit('ambulance.location_updated', {
      assignment_id: 'asg-1',
      latitude: 18.5211,
      longitude: 73.8571,
      accuracy_m: 8,
      heading: null,
      speed_mps: null,
      recorded_at: fresh,
      server_received_at: fresh,
    })
    await waitFor(() => expect(screen.queryByText('Location is temporarily unavailable')).not.toBeInTheDocument())
    expect(screen.getByText(/Live · updated/)).toBeInTheDocument()

    // An older fix arriving late must not replace the newer one.
    const old = new Date(Date.now() - 900_000).toISOString()
    realtime.emit('ambulance.location_updated', {
      assignment_id: 'asg-1',
      latitude: 1,
      longitude: 1,
      accuracy_m: 8,
      heading: null,
      speed_mps: null,
      recorded_at: old,
      server_received_at: old,
    })
    expect(screen.getByText(/Live · updated/)).toBeInTheDocument()
    expect(screen.queryByText('Location is temporarily unavailable')).not.toBeInTheDocument()
  })
})
