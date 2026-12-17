import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as discoveryService from '../../services/discovery.service'
import * as emergencyService from '../../services/emergency.service'
import * as patientsService from '../../services/patients.service'
import { page } from '../../test/fixtures'
import { makeDiscoveryHospital, makeProfile, makeRequestDetail } from '../../test/fixtures4'
import { renderApp, signInAs } from '../../test/utils'

vi.mock('../../services/auth.service')
vi.mock('../../services/patients.service')
vi.mock('../../services/discovery.service')
vi.mock('../../services/emergency.service')
// Leaflet needs a real browser; tests check the data around the map instead.
vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: () => null,
  CircleMarker: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  Tooltip: ({ children }: { children: ReactNode }) => <span>{children}</span>,
  Popup: () => null,
}))

function mockGeolocation(result: 'granted' | 'denied') {
  const getCurrentPosition = vi.fn((success: PositionCallback, failure?: PositionErrorCallback | null) => {
    if (result === 'granted') success({ coords: { latitude: 18.52041, longitude: 73.85671 } } as GeolocationPosition)
    else failure?.({ code: 1, PERMISSION_DENIED: 1 } as GeolocationPositionError)
  })
  Object.defineProperty(navigator, 'geolocation', { value: { getCurrentPosition }, configurable: true })
  return getCurrentPosition
}

describe('Patient dashboard and profile', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(emergencyService.listMyRequests).mockResolvedValue(page([]))
  })

  it('shows profile completion, empty request lists and no invented data', async () => {
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
    renderApp('/patient/dashboard')
    expect(await screen.findByRole('heading', { level: 1, name: 'Hello, Test patient' })).toBeInTheDocument()
    expect(await screen.findByText('Profile 17% complete')).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Profile completion' })).toHaveAttribute('aria-valuenow', '17')
    expect(screen.getByText('You have no active emergency requests.')).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('does not replace emergency medical care')
    expect(discoveryService.nearbyHospitals).not.toHaveBeenCalled() // no location, no search
  })

  it('uses the saved default location for nearby hospitals and lists active requests', async () => {
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(
      makeProfile({ default_location: { latitude: 18.52049, longitude: 73.85671 } }),
    )
    vi.mocked(discoveryService.nearbyHospitals).mockResolvedValue([makeDiscoveryHospital({ distance_km: 2.4 })])
    vi.mocked(emergencyService.listMyRequests).mockImplementation(async (params) =>
      params?.group === 'active' ? page([makeRequestDetail()]) : page([]),
    )
    renderApp('/patient/dashboard')
    expect(await screen.findByText('2.4 km away (straight line)')).toBeInTheDocument()
    // Coordinates are rounded to ~100 m before they leave the browser.
    expect(discoveryService.nearbyHospitals).toHaveBeenCalledWith(18.52, 73.857, 25, 3)
    const active = screen.getByRole('region', { name: 'Active requests' })
    expect(within(active).getByText('ER-261217-ABC234')).toBeInTheDocument()
    expect(within(active).getByText('Waiting for hospital review')).toBeInTheDocument()
  })

  it('saves the profile with validation', async () => {
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
    vi.mocked(patientsService.updateMyProfile).mockResolvedValue(makeProfile({ city: 'Pune' }))
    const user = userEvent.setup()
    renderApp('/patient/profile')
    const latitude = await screen.findByLabelText('Latitude')
    await user.type(latitude, '18.5')
    await user.click(screen.getByRole('button', { name: 'Save profile' }))
    expect(screen.getByText('Enter both latitude and longitude, or neither.')).toBeInTheDocument()
    expect(patientsService.updateMyProfile).not.toHaveBeenCalled()

    await user.clear(latitude)
    await user.type(screen.getByLabelText('City'), 'Pune')
    await user.selectOptions(screen.getByLabelText('Blood group'), 'O+')
    await user.click(screen.getByRole('button', { name: 'Save profile' }))
    expect(await screen.findByText('Profile saved.')).toBeInTheDocument()
    expect(patientsService.updateMyProfile).toHaveBeenCalledWith(
      expect.objectContaining({ city: 'Pune', blood_group: 'O+', default_location: null, medical_notes: null }),
    )
  })
})

describe('Hospital discovery, details and map', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
  })

  it('searches with server-side filters and shows availability with freshness', async () => {
    vi.mocked(discoveryService.searchHospitals).mockResolvedValue(page([makeDiscoveryHospital()]))
    const user = userEvent.setup()
    renderApp('/patient/hospitals')
    expect(await screen.findByRole('heading', { name: 'Sunrise Hospital' })).toBeInTheDocument()
    expect(screen.getByText(/2 of 20 available/)).toBeInTheDocument()
    expect(screen.getByText('Fresh')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Government / private'), 'government')
    await user.click(screen.getByLabelText('Emergency services only'))
    await user.selectOptions(screen.getByLabelText('Has availability in'), 'icu_beds')
    await waitFor(() =>
      expect(discoveryService.searchHospitals).toHaveBeenLastCalledWith(
        expect.objectContaining({ ownership_type: 'government', emergency_services: true, resource_category: 'icu_beds', page: 1 }),
      ),
    )
  })

  it('asks for location only on request and handles a denial', async () => {
    vi.mocked(discoveryService.searchHospitals).mockResolvedValue(page([]))
    const getPosition = mockGeolocation('denied')
    const user = userEvent.setup()
    renderApp('/patient/hospitals')
    expect(await screen.findByText('No approved hospitals match')).toBeInTheDocument()
    expect(getPosition).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Use my current location' }))
    expect(await screen.findByText(/Location permission was denied/)).toBeInTheDocument()
  })

  it('sorts by distance after the patient shares a location', async () => {
    vi.mocked(discoveryService.searchHospitals).mockResolvedValue(page([makeDiscoveryHospital({ distance_km: 1.2 })]))
    mockGeolocation('granted')
    const user = userEvent.setup()
    renderApp('/patient/hospitals')
    await user.click(await screen.findByRole('button', { name: 'Use my current location' }))
    await waitFor(() =>
      expect(discoveryService.searchHospitals).toHaveBeenLastCalledWith(expect.objectContaining({ lat: 18.52, lng: 73.857 })),
    )
    expect(await screen.findByText(/Showing distances from your device location/)).toBeInTheDocument()
  })

  it('shows hospital details with separate freshness and verification labels', async () => {
    vi.mocked(discoveryService.getPublicHospital).mockResolvedValue(makeDiscoveryHospital())
    vi.mocked(discoveryService.getPublicDepartments).mockResolvedValue([
      { id: 'd1', name: 'Cardiology', description: null, floor_or_location: 'Block B', specialist_count: 1 },
    ])
    vi.mocked(discoveryService.getPublicSpecialists).mockResolvedValue(
      page([{ id: 's1', department_id: 'd1', department_name: 'Cardiology', full_name: 'Dr. Meera Iyer', specialization: 'Cardiology', qualification: 'DM', experience_years: 12, consultation_fee: '800.00', availability_status: 'on_duty' }]),
    )
    vi.mocked(discoveryService.getPublicResources).mockResolvedValue([
      {
        id: 'r1', hospital_id: 'hospital-1', resource_type: 'icu_bed', category: 'icu_beds', tracking_mode: 'count',
        resource_name: 'ICU beds', description: null, unit: 'beds', total_quantity: 20, occupied_quantity: 18,
        available_quantity: 2, operational_status: null, verification_status: 'hospital_reported',
        freshness_status: 'stale', last_updated_at: '2026-12-17T01:00:00Z', last_verified_at: null, is_simulated: false,
      },
    ])
    renderApp('/patient/hospitals/hospital-1')
    expect(await screen.findByRole('heading', { level: 1, name: 'Sunrise Hospital' })).toBeInTheDocument()
    expect(await screen.findByText(/18 occupied · 20 total beds/)).toBeInTheDocument()
    expect(screen.getByText('Stale')).toBeInTheDocument()
    expect(screen.getByText('Hospital reported')).toBeInTheDocument()
    expect(screen.queryByText('Verified')).not.toBeInTheDocument()
    expect(await screen.findByText('Dr. Meera Iyer')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Request help from this hospital/ })).toHaveAttribute(
      'href',
      '/patient/emergency/new?hospital=hospital-1',
    )
  })

  it('shows hospitals on the map with an accessible list', async () => {
    vi.mocked(discoveryService.searchHospitals).mockResolvedValue(
      page([makeDiscoveryHospital(), makeDiscoveryHospital({ id: 'hospital-2', name: 'Riverside Hospital' })]),
    )
    const user = userEvent.setup()
    renderApp('/patient/map')
    expect(await screen.findByTestId('map')).toBeInTheDocument()
    const list = screen.getByRole('list', { name: 'Hospitals on the map' })
    await user.click(within(list).getByRole('button', { name: /Riverside Hospital/ }))
    expect(within(list).getByRole('button', { name: /Riverside Hospital/ })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('heading', { name: 'Riverside Hospital' })).toBeInTheDocument()
  })

  it('shows an error state when discovery fails', async () => {
    vi.mocked(discoveryService.searchHospitals).mockRejectedValue(new ApiError('Cannot reach the HealthGrid API.', null, 'network_error'))
    renderApp('/patient/hospitals')
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the HealthGrid API.')
  })
})
