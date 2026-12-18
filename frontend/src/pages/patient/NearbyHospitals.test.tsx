import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as discoveryService from '../../services/discovery.service'
import type { DiscoveredDetail, LinkCandidate, NearbyHospital, NearbyResponse } from '../../types/discovery'
import { renderApp, signInAs } from '../../test/utils'

vi.mock('../../services/auth.service')
vi.mock('../../services/discovery.service')
// Leaflet needs a real browser; tests check the data and legend around the map instead.
vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: () => null,
  Circle: () => null,
  CircleMarker: ({ children }: { children: ReactNode }) => <div data-testid="marker">{children}</div>,
  Tooltip: ({ children }: { children: ReactNode }) => <span>{children}</span>,
  Popup: () => null,
  useMap: () => ({ setView: () => {} }),
  useMapEvents: () => null,
}))

function mockGeolocation(result: 'granted' | 'denied', permission: PermissionState = 'prompt') {
  const getCurrentPosition = vi.fn((success: PositionCallback, failure?: PositionErrorCallback | null) => {
    if (result === 'granted') success({ coords: { latitude: 28.63112, longitude: 77.37408 } } as GeolocationPosition)
    else failure?.({ code: 1, PERMISSION_DENIED: 1 } as GeolocationPositionError)
  })
  Object.defineProperty(navigator, 'geolocation', { value: { getCurrentPosition }, configurable: true })
  Object.defineProperty(navigator, 'permissions', {
    value: { query: vi.fn().mockResolvedValue({ state: permission }) },
    configurable: true,
  })
  return getCurrentPosition
}

function discovered(overrides: Partial<NearbyHospital> = {}): NearbyHospital {
  return {
    id: 'disc-1',
    kind: 'discovered',
    discovery_status: 'discovered_unverified',
    name: 'Synthetic Lotus Hospital',
    latitude: 28.649,
    longitude: 77.374,
    address: null,
    city: 'Noida',
    state: null,
    postcode: null,
    country: null,
    phone: null,
    website: null,
    facility_type: 'hospital',
    emergency: 'unknown',
    specialties: [],
    distance_km: 2.0,
    data_quality: 40,
    sources: [{ source: 'openstreetmap', external_id: 'osm:node:101', last_seen_at: '2026-12-19T08:00:00Z', url: 'https://www.openstreetmap.org/node/101' }],
    last_updated_at: '2026-12-19T08:00:00Z',
    resources_known: false,
    resource_summary: [],
    can_receive_requests: false,
    possible_duplicate_of: null,
    partner_hospital_id: null,
    is_simulated: false,
    route: null,
    suitability: null,
    ...overrides,
  }
}

function partner(overrides: Partial<NearbyHospital> = {}): NearbyHospital {
  return discovered({
    id: 'hosp-9',
    kind: 'partner',
    discovery_status: 'verified_partner',
    name: 'Synthetic Partner Hospital',
    distance_km: 4.1,
    data_quality: null,
    emergency: 'yes',
    sources: [{ source: 'healthgrid', external_id: null, last_seen_at: null, url: null }],
    resources_known: true,
    resource_summary: [
      {
        category: 'icu_beds',
        label: 'ICU beds',
        tracking_mode: 'count',
        resource_count: 1,
        total_quantity: 10,
        available_quantity: 4,
        operational_count: 0,
        verified_count: 0,
        oldest_update_at: '2026-12-19T08:30:00Z',
        freshness_status: 'fresh',
      },
    ],
    can_receive_requests: true,
    partner_hospital_id: 'hosp-9',
    is_simulated: true,
    ...overrides,
  })
}

function response(items: NearbyHospital[], overrides: Partial<NearbyResponse> = {}): NearbyResponse {
  return {
    items,
    total: items.length,
    radius_km: 25,
    sort: 'distance',
    provider: {
      source: 'openstreetmap',
      status: 'fresh',
      refreshed_at: '2026-12-19T08:00:00Z',
      message: 'Refreshed from OpenStreetMap just now.',
      attribution: 'Hospital locations © OpenStreetMap contributors, available under the Open Database License (ODbL). Not verified by HealthGrid.',
    },
    counts: {},
    routing_enabled: false,
    ...overrides,
  }
}

describe('Nearby hospitals (automatic discovery)', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
  })

  it('asks for the location on opening and shows hospitals that never registered', async () => {
    const getPosition = mockGeolocation('granted')
    vi.mocked(discoveryService.discoverNearby).mockResolvedValue(
      response([discovered(), partner()], { counts: { discovered_unverified: 1, verified_partner: 1 } }),
    )
    renderApp('/patient/map')
    await waitFor(() => expect(getPosition).toHaveBeenCalledTimes(1))
    await waitFor(() =>
      expect(discoveryService.discoverNearby).toHaveBeenCalledWith(
        expect.objectContaining({ latitude: 28.631, longitude: 77.374, radius_km: 25, sort: 'distance' }),
      ),
    )
    const card = await screen.findByRole('article', { name: 'Synthetic Lotus Hospital' })
    expect(within(card).getByText('Not registered with HealthGrid')).toBeInTheDocument()
    expect(within(card).getByText('Resource availability unknown')).toBeInTheDocument()
    expect(within(card).getByText(/Discovered from OpenStreetMap/)).toBeInTheDocument()
    expect(within(card).getByText(/not known for this hospital/)).toBeInTheDocument()
    expect(within(card).getByRole('link', { name: 'Synthetic Lotus Hospital' })).toHaveAttribute(
      'href',
      '/patient/discovered-hospitals/disc-1',
    )
    const partnerCard = screen.getByRole('article', { name: 'Synthetic Partner Hospital' })
    expect(within(partnerCard).getByText('HealthGrid verified partner')).toBeInTheDocument()
    expect(within(partnerCard).getByText(/4 of 10 available/)).toBeInTheDocument()
    expect(within(partnerCard).queryByText('Resource availability unknown')).not.toBeInTheDocument()
    expect(screen.getByText('Hospital data refreshed just now')).toBeInTheDocument()
    expect(screen.getAllByText(/OpenStreetMap contributors/).length).toBeGreaterThan(0)
    expect(screen.getByText(/2 hospitals within 25 km: 1 HealthGrid verified partner, 1 other/)).toBeInTheDocument()
    const legend = screen.getByRole('list', { name: 'Map legend' })
    expect(within(legend).getByText('Not registered with HealthGrid')).toBeInTheDocument()
    expect(screen.getAllByTestId('marker')).toHaveLength(3) // search point + 2 hospitals
  })

  it('works without location permission: manual entry, then radius change', async () => {
    mockGeolocation('denied')
    vi.mocked(discoveryService.discoverNearby).mockResolvedValue(response([discovered()]))
    const user = userEvent.setup()
    renderApp('/patient/map')
    expect(await screen.findByText(/Location permission was denied/)).toBeInTheDocument()
    expect(screen.getByText('Choose a location to find hospitals')).toBeInTheDocument()
    expect(discoveryService.discoverNearby).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Enter manually' }))
    await user.type(screen.getByLabelText('Latitude'), '28.5360')
    await user.type(screen.getByLabelText('Longitude'), '77.3910')
    await user.click(screen.getByRole('button', { name: 'Use these coordinates' }))
    await waitFor(() =>
      expect(discoveryService.discoverNearby).toHaveBeenLastCalledWith(
        expect.objectContaining({ latitude: 28.536, longitude: 77.391, radius_km: 25 }),
      ),
    )
    await user.selectOptions(screen.getByLabelText('Radius'), '10')
    await waitFor(() =>
      expect(discoveryService.discoverNearby).toHaveBeenLastCalledWith(expect.objectContaining({ radius_km: 10 })),
    )
    await user.selectOptions(screen.getByLabelText('Sort by'), 'suitability')
    await waitFor(() =>
      expect(discoveryService.discoverNearby).toHaveBeenLastCalledWith(expect.objectContaining({ sort: 'suitability' })),
    )
  })

  it('does not prompt again when the permission was already denied', async () => {
    const getPosition = mockGeolocation('granted', 'denied')
    renderApp('/patient/map')
    expect(await screen.findByText('Choose a location to find hospitals')).toBeInTheDocument()
    expect(await screen.findByText(/Location permission was denied/)).toBeInTheDocument()
    expect(getPosition).not.toHaveBeenCalled()
  })

  it('keeps asking while the server refreshes external data in the background', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      mockGeolocation('granted')
      const refreshing = response([], {
        provider: { source: 'openstreetmap', status: 'refreshing', refreshed_at: null, message: 'Looking up hospitals…', attribution: 'x' },
      })
      vi.mocked(discoveryService.discoverNearby).mockResolvedValueOnce(refreshing).mockResolvedValue(response([discovered()]))
      renderApp('/patient/map')
      expect(await screen.findByText('Looking for hospitals in public map data…')).toBeInTheDocument()
      expect(screen.queryByText(/No hospitals found/)).not.toBeInTheDocument()
      await vi.advanceTimersByTimeAsync(5100)
      expect(await screen.findByRole('article', { name: 'Synthetic Lotus Hospital' })).toBeInTheDocument()
      expect(discoveryService.discoverNearby).toHaveBeenCalledTimes(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('labels stale cached data and an unavailable provider', async () => {
    mockGeolocation('granted')
    vi.mocked(discoveryService.discoverNearby).mockResolvedValue(
      response([discovered()], {
        provider: {
          source: 'openstreetmap',
          status: 'stale',
          refreshed_at: '2026-12-10T08:00:00Z',
          message: 'The map data service did not respond. Showing hospitals stored from an earlier refresh; they may be out of date.',
          attribution: 'Hospital locations © OpenStreetMap contributors',
        },
      }),
    )
    renderApp('/patient/map')
    expect(await screen.findByText('Showing stored hospital data, which may be out of date')).toBeInTheDocument()
    expect(screen.getAllByText(/Last external data refresh:/).length).toBeGreaterThanOrEqual(2) // banner + card
    expect(screen.getByRole('article', { name: 'Synthetic Lotus Hospital' })).toBeInTheDocument()
  })

  it('shows an empty state with a hint, and errors with a retry', async () => {
    mockGeolocation('granted')
    vi.mocked(discoveryService.discoverNearby).mockResolvedValueOnce(
      response([], {
        provider: { source: 'openstreetmap', status: 'unavailable', refreshed_at: null, message: 'No stored hospital data for this area yet.', attribution: 'x' },
      }),
    )
    renderApp('/patient/map')
    expect(await screen.findByText('No hospitals found within 25 km')).toBeInTheDocument()
    expect(screen.getByText('Try a larger radius or another location.')).toBeInTheDocument()
    expect(screen.getByText('Hospital map data could not be loaded')).toBeInTheDocument()
  })

  it('shows a network error with retry', async () => {
    mockGeolocation('granted')
    vi.mocked(discoveryService.discoverNearby).mockRejectedValue(new ApiError('Cannot reach the HealthGrid API.', null, 'network_error'))
    renderApp('/patient/map')
    expect(await screen.findByRole('alert')).toHaveTextContent('Cannot reach the HealthGrid API.')
  })
})

describe('Discovered hospital details', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
  })

  function detail(overrides: Partial<DiscoveredDetail> = {}): DiscoveredDetail {
    return {
      ...discovered({ distance_km: null }),
      operator_type: null,
      first_discovered_at: '2026-12-19T08:00:00Z',
      source_updated_at: null,
      external_tags: { amenity: 'hospital', name: 'Synthetic Lotus Hospital' },
      attribution: 'Hospital locations © OpenStreetMap contributors, available under the Open Database License (ODbL). Not verified by HealthGrid.',
      ...overrides,
    }
  }

  it('shows public data, unknown fields and the source, without partner actions', async () => {
    vi.mocked(discoveryService.getDiscoveredHospital).mockResolvedValue(
      detail({ discovery_status: 'registered_pending_verification' }),
    )
    renderApp('/patient/discovered-hospitals/disc-1')
    expect(await screen.findByRole('heading', { name: 'Synthetic Lotus Hospital' })).toBeInTheDocument()
    expect(screen.getAllByText('Registered with HealthGrid, verification pending').length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText('Resource availability unknown')).toBeInTheDocument()
    expect(screen.getAllByText('Not recorded').length).toBeGreaterThanOrEqual(3) // phone, website, operator...
    expect(screen.getByText(/waiting for verification/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /View the source record/ })).toHaveAttribute(
      'href',
      'https://www.openstreetmap.org/node/101',
    )
    expect(screen.queryByRole('link', { name: /Request help/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Request/ })).not.toBeInTheDocument()
  })

  it('shows a not-found error', async () => {
    vi.mocked(discoveryService.getDiscoveredHospital).mockRejectedValue(new ApiError('Hospital not found.', 404, 'hospital_not_found'))
    renderApp('/patient/discovered-hospitals/missing')
    expect(await screen.findByRole('alert')).toHaveTextContent('Hospital not found.')
  })
})

describe('Possible duplicate review (verification staff)', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('verification_staff')
  })

  const candidate: LinkCandidate = {
    id: 'disc-2',
    external_id: 'osm:way:202',
    source: 'openstreetmap',
    name: 'Synthetic River Hospital',
    address: null,
    city: 'Noida',
    latitude: 28.68,
    longitude: 77.37,
    candidate_hospital_id: 'hosp-3',
    candidate_hospital_name: 'Synthetic River Heart Hospital',
    candidate_status: 'approved',
    distance_m: 220,
    is_simulated: false,
  }

  it('links a confirmed duplicate after confirmation', async () => {
    vi.mocked(discoveryService.listLinkReviews).mockResolvedValueOnce([candidate]).mockResolvedValue([])
    vi.mocked(discoveryService.decideLinkReview).mockResolvedValue(undefined)
    const user = userEvent.setup()
    renderApp('/verification/duplicates')
    expect(await screen.findByText('Synthetic River Hospital')).toBeInTheDocument()
    expect(screen.getByText('220 m')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Same hospital' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText(/one listing/)).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Link records' }))
    await waitFor(() => expect(discoveryService.decideLinkReview).toHaveBeenCalledWith('disc-2', 'link'))
    expect(await screen.findByText('No possible duplicates to review')).toBeInTheDocument()
  })

  it('is not reachable for patients', async () => {
    signInAs('patient')
    renderApp('/verification/duplicates')
    await waitFor(() => expect(discoveryService.listLinkReviews).not.toHaveBeenCalled())
    expect(screen.queryByRole('heading', { name: 'Possible duplicates' })).not.toBeInTheDocument()
  })
})
