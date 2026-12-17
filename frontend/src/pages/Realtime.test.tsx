import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as authService from '../services/auth.service'
import * as discoveryService from '../services/discovery.service'
import * as emergencyService from '../services/emergency.service'
import * as hospitalsService from '../services/hospitals.service'
import * as patientsService from '../services/patients.service'
import * as resourcesService from '../services/resources.service'
import { makeHospital, makeResource, page } from '../test/fixtures'
import { makeDiscoveryHospital, makeHospitalRequest, makeProfile, makeRequestDetail } from '../test/fixtures4'
import { FakeSocket, realtime } from '../test/realtime'
import { renderApp, signInAs } from '../test/utils'
import type { CatalogueEntry } from '../types/resource'

vi.mock('../services/auth.service')
vi.mock('../services/hospitals.service')
vi.mock('../services/resources.service')
vi.mock('../services/discovery.service')
vi.mock('../services/emergency.service')
vi.mock('../services/patients.service')

const CATALOGUE: CatalogueEntry[] = [
  {
    resource_type: 'icu_bed',
    category: 'icu_beds',
    category_label: 'ICU beds',
    label: 'ICU beds',
    unit: 'beds',
    tracking_mode: 'count',
    description: 'Adult intensive care beds.',
    requires_custom_name: false,
  },
]

async function connected() {
  await waitFor(() => expect(realtime.client?.state).toBe('connected'))
}

function resourceEvent(version: number, overrides: Record<string, unknown> = {}) {
  return {
    hospital_id: 'hospital-1',
    resource_id: 'resource-icu',
    resource_type: 'icu_bed',
    category: 'icu_beds',
    tracking_mode: 'count',
    resource_name: 'ICU beds',
    unit: 'beds',
    total_quantity: 20,
    occupied_quantity: 10,
    reserved_quantity: 2,
    out_of_service_quantity: 1,
    available_quantity: 7,
    operational_status: null,
    verification_status: 'hospital_reported',
    freshness_status: 'fresh',
    last_updated_at: new Date().toISOString(),
    last_verified_at: null,
    is_active: true,
    version,
    ...overrides,
  }
}

function requestEvent(id = 'req-1', status = 'accepted') {
  return {
    request_id: id,
    request_number: 'ER-261217-NEW001',
    status,
    previous_status: 'pending_hospital_review',
    request_type: 'icu_requirement',
    priority: 'high',
    hospital_id: 'hospital-1',
    updated_at: new Date().toISOString(),
  }
}

describe('Connection status and lifecycle', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
    vi.mocked(emergencyService.listMyRequests).mockResolvedValue(page([]))
  })

  it('shows live / reconnecting / offline states and reconnects on demand', async () => {
    renderApp('/patient/requests')
    expect(await screen.findByText('Live updates on')).toBeInTheDocument()
    expect(realtime.latest().url).toContain('ticket=test-ticket')

    FakeSocket.autoReady = false
    act(() => realtime.latest().drop(1006))
    expect(await screen.findByText('Reconnecting…')).toBeInTheDocument()

    act(() => {
      window.dispatchEvent(new Event('offline'))
    })
    expect(await screen.findByText(/Offline — showing latest available data/)).toBeInTheDocument()

    FakeSocket.autoReady = true
    await userEvent.setup().click(screen.getByRole('button', { name: 'Reconnect' }))
    expect(await screen.findByText('Live updates on')).toBeInTheDocument()
  })

  it('closes the WebSocket on sign-out', async () => {
    vi.mocked(authService.logout).mockResolvedValue(undefined)
    renderApp('/patient/requests')
    await screen.findByText('Live updates on')
    const socket = realtime.latest()
    await userEvent.setup().click(screen.getAllByRole('button', { name: 'Sign out' })[0])
    await waitFor(() => expect(socket.closedWith).toBe(1000))
    expect(realtime.client?.state).toBe('idle')
    expect(screen.queryByText('Live updates on')).not.toBeInTheDocument()
  })
})

describe('Patient live updates', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
  })

  it('request tracking updates on a status event and after a reconnect, ignoring duplicates', async () => {
    vi.mocked(emergencyService.getMyRequest)
      .mockResolvedValueOnce(makeRequestDetail())
      .mockResolvedValue(makeRequestDetail({ status: 'accepted' }))
    renderApp('/patient/requests/req-1')
    expect(await screen.findAllByText('Waiting for hospital review')).not.toHaveLength(0)
    await connected()
    await waitFor(() => expect(realtime.latest().subscriptions()).toContain('request:req-1'))

    realtime.emit('emergency_request.accepted', requestEvent(), 'evt-1')
    realtime.emit('emergency_request.accepted', requestEvent(), 'evt-1') // duplicate
    expect(await screen.findAllByText('Accepted by hospital')).not.toHaveLength(0)
    expect(emergencyService.getMyRequest).toHaveBeenCalledTimes(2)

    // Another request's event does not reload this page.
    realtime.emit('emergency_request.accepted', requestEvent('req-other'))
    await new Promise((resolve) => setTimeout(resolve, 400))
    expect(emergencyService.getMyRequest).toHaveBeenCalledTimes(2)

    // Missed events while offline: after reconnecting, the page re-reads REST state.
    act(() => realtime.latest().drop(1006))
    await waitFor(() => expect(emergencyService.getMyRequest).toHaveBeenCalledTimes(3))
    expect(realtime.latest().subscriptions()).toContain('request:req-1') // restored
  })

  it('hospital details subscribe to that hospital and reload resources on change', async () => {
    vi.mocked(discoveryService.getPublicHospital).mockResolvedValue(makeDiscoveryHospital({ id: 'hospital-1' }))
    vi.mocked(discoveryService.getPublicDepartments).mockResolvedValue([])
    vi.mocked(discoveryService.getPublicSpecialists).mockResolvedValue(page([]))
    vi.mocked(discoveryService.getPublicResources).mockResolvedValue([])
    renderApp('/patient/hospitals/hospital-1')
    await screen.findByRole('heading', { level: 1 })
    await connected()
    await waitFor(() => expect(realtime.latest().subscriptions()).toContain('public:hospital:hospital-1'))
    realtime.emit('resource.availability_changed', resourceEvent(4))
    await waitFor(() => expect(discoveryService.getPublicResources).toHaveBeenCalledTimes(2))
    realtime.emit('resource.availability_changed', resourceEvent(5, { hospital_id: 'other' }))
    await new Promise((resolve) => setTimeout(resolve, 400))
    expect(discoveryService.getPublicResources).toHaveBeenCalledTimes(2)
  })
})

describe('Hospital live updates', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(makeHospital())
  })

  it('patches a resource row from the event (newer versions only)', async () => {
    vi.mocked(resourcesService.getCatalogue).mockResolvedValue(CATALOGUE)
    vi.mocked(resourcesService.listMyResources).mockResolvedValue([makeResource({ version: 3 })])
    renderApp('/hospital/resources')
    expect(await screen.findByRole('img', { name: '2 of 20 available' })).toBeInTheDocument()
    await connected()

    realtime.emit('resource.availability_changed', resourceEvent(4))
    expect(await screen.findByRole('img', { name: '7 of 20 available' })).toBeInTheDocument()

    realtime.emit('resource.availability_changed', resourceEvent(2, { available_quantity: 0 })) // older
    expect(screen.getByRole('img', { name: '7 of 20 available' })).toBeInTheDocument()
  })

  it('announces a new incoming request (number only) and reloads the list', async () => {
    vi.mocked(emergencyService.listHospitalRequests)
      .mockResolvedValueOnce(page([]))
      .mockResolvedValue(page([makeHospitalRequest({ id: 'req-9', request_number: 'ER-261217-NEW001' })]))
    renderApp('/hospital/requests')
    await screen.findByText(/No emergency requests/i)
    await connected()
    realtime.emit('emergency_request.created', requestEvent('req-9', 'pending_hospital_review'))
    expect(await screen.findByText('New request ER-261217-NEW001 is waiting for your review.')).toBeInTheDocument()
    await waitFor(() => expect(emergencyService.listHospitalRequests).toHaveBeenCalledTimes(2))
    realtime.emit('emergency_request.created', requestEvent('req-9', 'pending_hospital_review'))
    expect(screen.getByText('New request ER-261217-NEW001 is waiting for your review.')).toBeInTheDocument()
  })
})
