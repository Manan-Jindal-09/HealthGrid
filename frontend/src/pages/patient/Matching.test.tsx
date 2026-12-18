import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as emergencyService from '../../services/emergency.service'
import * as matchingService from '../../services/matching.service'
import * as patientsService from '../../services/patients.service'
import { makeProfile, makeRequestDetail } from '../../test/fixtures4'
import { realtime } from '../../test/realtime'
import { renderApp, signInAs } from '../../test/utils'
import type { MatchingResult, Recommendation } from '../../types/matching'

vi.mock('../../services/auth.service')
vi.mock('../../services/patients.service')
vi.mock('../../services/emergency.service')
vi.mock('../../services/matching.service')
// Leaflet needs a real browser; tests check the markers' text instead.
vi.mock('react-leaflet', () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: () => null,
  CircleMarker: ({ children, eventHandlers }: { children: ReactNode; eventHandlers?: { click?: () => void } }) => (
    <button type="button" data-testid="marker" onClick={eventHandlers?.click}>
      {children}
    </button>
  ),
  Tooltip: ({ children }: { children: ReactNode }) => <span>{children}</span>,
  Popup: () => null,
}))

const recent = new Date(Date.now() - 4 * 60_000).toISOString()

function rec(id: string, name: string, rank: number, overrides: Partial<Recommendation> = {}): Recommendation {
  return {
    rank,
    eligibility_status: 'eligible',
    hospital: {
      id,
      name,
      hospital_type: 'general_hospital',
      ownership_type: 'government',
      city: 'Pune',
      address_line: '1 Synthetic Road',
      latitude: 18.53,
      longitude: 73.86,
      emergency_services_available: true,
      verification_status: 'approved',
    },
    overall_score: 90 - rank * 5,
    distance: { distance_km: 2 * rank, source: 'postgis', straight_line: true },
    eta: null,
    score_breakdown: [
      { key: 'resource_availability', label: 'Resource availability', score: 84, weight: 35, effective_weight: 0.41 },
      { key: 'distance', label: 'Distance', score: 100, weight: 25, effective_weight: 0.29 },
      { key: 'department_suitability', label: 'Department / specialist', score: null, weight: 10, effective_weight: 0 },
    ],
    requirements: [
      {
        key: 'category:icu_beds',
        label: 'ICU beds',
        category: 'icu_beds',
        state: 'confirmed',
        resource_id: `${id}-icu`,
        resource_name: 'ICU beds',
        resource_type: 'icu_bed',
        tracking_mode: 'count',
        available_quantity: 3,
        total_quantity: 10,
        unit: 'beds',
        operational_status: null,
        verification_status: 'hospital_reported',
        freshness_status: 'fresh',
        last_updated_at: recent,
        version: 2,
      },
    ],
    department_match: null,
    matching_reasons: ['ICU beds: 3 beds reported available (updated 4 min ago).'],
    warnings: ['ICU beds figures are hospital-reported, not independently verified.'],
    ...overrides,
  }
}

function result(overrides: Partial<MatchingResult> = {}): MatchingResult {
  return {
    recommendation_id: 'run-1',
    emergency_request_id: 'req-1',
    request_number: 'ER-261217-ABC234',
    request_status: 'submitted',
    selectable: true,
    generated_at: new Date().toISOString(),
    algorithm_version: '1.0',
    location_source: 'emergency_request',
    criteria: {
      requirements: [
        { key: 'category:icu_beds', label: 'ICU beds', category: 'icu_beds', resource_types: ['icu_bed'], source: 'request_type' },
      ],
      radius_km: 50,
      hospital_types: [],
      ownership_types: [],
      department: null,
      specialization: null,
      emergency_services_only: false,
      limit: 10,
    },
    results: [rec('h-1', 'Synthetic Alpha', 1), rec('h-2', 'Synthetic Beta', 2, { eta: { duration_minutes: 14.4, route_distance_km: 5.1, source: 'osrm', traffic_aware: false } })],
    provisional_results: [
      rec('h-3', 'Synthetic Stale', 1, {
        eligibility_status: 'provisional',
        warnings: ['ICU beds data is stale (last updated 5 h ago); availability is not confirmed. Contact the hospital to confirm.'],
      }),
    ],
    excluded_hospitals: [
      { hospital_id: 'h-4', name: 'Synthetic Full', city: 'Pune', distance_km: 1.2, reason_codes: ['resource_none_available'], reasons: ['No ICU beds currently reported available.'] },
    ],
    eligible_count: 2,
    provisional_count: 1,
    excluded_count: 1,
    candidates_considered: 4,
    routing: { provider: null, available: false, note: 'Routing is not configured.' },
    limitations: ['Scores show how well the hospitals’ reported data matches your request.'],
    ...overrides,
  }
}

const submitted = () => makeRequestDetail({ status: 'submitted', hospital: null, allowed_actions: ['cancel', 'select_hospital'] })

describe('Hospital matching', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('patient')
    vi.mocked(patientsService.getMyProfile).mockResolvedValue(makeProfile())
    vi.mocked(emergencyService.getMyRequest).mockResolvedValue(submitted())
  })

  it('runs matching on request and shows ranked, explained recommendations', async () => {
    vi.mocked(matchingService.getLatestRecommendation).mockResolvedValue(null)
    vi.mocked(matchingService.runMatching).mockResolvedValue(result())
    const user = userEvent.setup()
    renderApp('/patient/matching/req-1')

    expect(await screen.findByText('No recommendations yet')).toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent('contact your local emergency services')
    await user.selectOptions(screen.getByLabelText('Maximum distance'), '25')
    await user.selectOptions(screen.getByLabelText('Also needs (optional)'), 'ct_scanner')
    await user.type(screen.getByLabelText('Department (optional)'), 'Cardiology')
    await user.click(screen.getByRole('button', { name: /Find suitable hospitals/ }))

    expect(matchingService.runMatching).toHaveBeenCalledWith(
      expect.objectContaining({
        emergency_request_id: 'req-1',
        max_radius_km: 25,
        resource_types: ['ct_scanner'],
        department: 'Cardiology',
      }),
    )
    const alpha = await screen.findByRole('article', { name: 'Rank 1: Synthetic Alpha' })
    expect(within(alpha).getByText('85.0')).toBeInTheDocument()
    expect(within(alpha).getByText('match score / 100')).toBeInTheDocument()
    expect(within(alpha).getByText('Travel time not available')).toBeInTheDocument()
    expect(within(alpha).getByText(/3 beds reported available/)).toBeInTheDocument()
    expect(within(alpha).getByText(/hospital-reported, not independently verified/)).toBeInTheDocument()
    expect(within(alpha).getByText('Not applicable')).toBeInTheDocument() // department not requested
    const beta = screen.getByRole('article', { name: 'Rank 2: Synthetic Beta' })
    expect(within(beta).getByText(/About 14 min by road/)).toHaveTextContent('no live traffic')

    // Unconfirmed list is separate and labelled; excluded hospitals explain why.
    const provisional = screen.getByRole('region', { name: 'Unconfirmed availability' })
    expect(within(provisional).getByText(/ICU beds data is stale/)).toBeInTheDocument()
    expect(screen.getByText('Not suitable for this request (1)')).toBeInTheDocument()
    expect(screen.getByText('No ICU beds currently reported available.')).toBeInTheDocument()
    // Map: request location and rank markers.
    expect(screen.getByText('Request location')).toBeInTheDocument()
    expect(screen.getAllByTestId('marker')).toHaveLength(4)
  })

  it('compares shortlisted hospitals side by side', async () => {
    vi.mocked(matchingService.getLatestRecommendation).mockResolvedValue(result())
    const user = userEvent.setup()
    renderApp('/patient/matching/req-1')

    const alpha = await screen.findByRole('article', { name: 'Rank 1: Synthetic Alpha' })
    await user.click(within(alpha).getByLabelText('Compare'))
    expect(screen.queryByRole('heading', { name: 'Compare hospitals' })).not.toBeInTheDocument()
    await user.click(within(screen.getByRole('article', { name: 'Rank 2: Synthetic Beta' })).getByLabelText('Compare'))
    expect(screen.getByRole('heading', { name: 'Compare hospitals' })).toBeInTheDocument()
    const row = screen.getByRole('row', { name: /Travel time \(estimate\)/ })
    expect(row).toHaveTextContent('Not available')
    expect(row).toHaveTextContent('14 min')
    expect(screen.getByRole('row', { name: /ICU beds: verification/ })).toHaveTextContent('Hospital reported')
    await user.click(screen.getByRole('button', { name: 'Clear comparison' }))
    expect(screen.queryByRole('heading', { name: 'Compare hospitals' })).not.toBeInTheDocument()
  })

  it('lists nearby hospitals that are not on HealthGrid separately, unscored', async () => {
    vi.mocked(matchingService.getLatestRecommendation).mockResolvedValue(
      result({
        nearby_not_on_healthgrid: [
          {
            discovered_id: 'disc-7',
            name: 'Synthetic Unregistered',
            city: 'Pune',
            address: null,
            latitude: 18.53,
            longitude: 73.85,
            distance_km: 1.1,
            emergency: 'yes',
            discovery_status: 'discovered_unverified',
            source: 'openstreetmap',
            external_id: 'osm:node:301',
            is_simulated: false,
          },
        ],
        discovery: { status: 'fresh', refreshed_at: null, message: 'Refreshed.', attribution: 'Hospital locations © OpenStreetMap contributors' },
      }),
    )
    renderApp('/patient/matching/req-1')
    const section = await screen.findByRole('region', { name: /Nearby hospitals not on HealthGrid \(1\)/ })
    expect(within(section).getByRole('link', { name: 'Synthetic Unregistered' })).toHaveAttribute(
      'href',
      '/patient/discovered-hospitals/disc-7',
    )
    expect(within(section).getByText(/availability is unknown/)).toBeInTheDocument()
    expect(within(section).queryByText(/Rank/)).not.toBeInTheDocument()
  })

  it('sends the request to the chosen hospital through the existing workflow', async () => {
    vi.mocked(matchingService.getLatestRecommendation).mockResolvedValue(result())
    vi.mocked(emergencyService.selectHospitalForRequest).mockResolvedValue(makeRequestDetail())
    const user = userEvent.setup()
    const { router } = renderApp('/patient/matching/req-1')

    const beta = await screen.findByRole('article', { name: 'Rank 2: Synthetic Beta' })
    await user.click(within(beta).getByRole('button', { name: /Send my request here/ }))
    const dialog = screen.getByRole('dialog')
    expect(dialog).toHaveTextContent('Sending is not an acceptance')
    vi.mocked(emergencyService.getMyRequest).mockResolvedValue(makeRequestDetail())
    await user.click(within(dialog).getByRole('button', { name: 'Send request' }))

    expect(emergencyService.selectHospitalForRequest).toHaveBeenCalledWith('req-1', 'h-2')
    await waitFor(() => expect(router.state.location.pathname).toBe('/patient/requests/req-1'))
    expect(await screen.findByText('Sent to Synthetic Beta')).toBeInTheDocument()
    expect(screen.getAllByText('Waiting for hospital review').length).toBeGreaterThan(0)
  })

  it('marks recommendations outdated when a listed hospital changes, and refreshes on request', async () => {
    vi.mocked(matchingService.getLatestRecommendation).mockResolvedValue(result())
    vi.mocked(matchingService.runMatching).mockResolvedValue(
      result({ recommendation_id: 'run-2', results: [rec('h-2', 'Synthetic Beta', 1)] }),
    )
    const user = userEvent.setup()
    renderApp('/patient/matching/req-1')
    await screen.findByRole('article', { name: 'Rank 1: Synthetic Alpha' })
    await waitFor(() =>
      expect(realtime.latest().subscriptions()).toEqual(
        expect.arrayContaining(['public:hospital:h-1', 'public:hospital:h-2', 'public:hospital:h-3', 'public:hospital:h-4']),
      ),
    )

    realtime.emit('resource.availability_changed', { hospital_id: 'some-other-hospital', resource_id: 'x' })
    expect(screen.queryByText('Recommendations may be outdated')).not.toBeInTheDocument()
    realtime.emit('resource.availability_changed', { hospital_id: 'h-1', resource_id: 'h-1-icu', version: 3 })
    expect(await screen.findByText('Recommendations may be outdated')).toBeInTheDocument()
    expect(screen.getByText(/Availability at Synthetic Alpha changed/)).toBeInTheDocument()
    expect(matchingService.runMatching).not.toHaveBeenCalled() // never re-run automatically

    await user.click(screen.getAllByRole('button', { name: 'Refresh recommendations' })[0])
    expect(await screen.findByRole('article', { name: 'Rank 1: Synthetic Beta' })).toBeInTheDocument()
    expect(screen.queryByText('Recommendations may be outdated')).not.toBeInTheDocument()
  })

  it('handles empty results, closed requests and errors', async () => {
    vi.mocked(matchingService.getLatestRecommendation).mockResolvedValue(
      result({ results: [], provisional_results: [], excluded_hospitals: [], eligible_count: 0, provisional_count: 0, excluded_count: 0 }),
    )
    vi.mocked(matchingService.runMatching).mockRejectedValue(
      new ApiError('Too many attempts. Try again in 60 seconds.', 429, 'rate_limited'),
    )
    const user = userEvent.setup()
    renderApp('/patient/matching/req-1')
    expect(await screen.findByText('No confirmed match')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Refresh recommendations' }))
    expect(await screen.findByText('Too many attempts. Try again in 60 seconds.')).toBeInTheDocument()
  })

  it('shows no send action once the request is with a hospital or closed', async () => {
    vi.mocked(emergencyService.getMyRequest).mockResolvedValue(makeRequestDetail({ status: 'cancelled', is_active: false }))
    vi.mocked(matchingService.getLatestRecommendation).mockResolvedValue(result({ request_status: 'cancelled', selectable: false }))
    renderApp('/patient/matching/req-1')
    expect(await screen.findByText('This request is closed')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Send my request here/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Refresh recommendations/ })).not.toBeInTheDocument()
  })

  it('links from a submitted request to the recommendations', async () => {
    const user = userEvent.setup()
    const { router } = renderApp('/patient/requests/req-1')
    await user.click(await screen.findByRole('link', { name: /Find suitable hospitals/ }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/patient/matching/req-1'))
  })
})
