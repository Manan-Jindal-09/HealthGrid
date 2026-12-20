import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as hospitalsService from '../../services/hospitals.service'
import * as resourcesService from '../../services/resources.service'
import { makeHistoryEntry, makeHospital, makeResource, page } from '../../test/fixtures'
import { renderApp, signInAs } from '../../test/utils'
import type { CatalogueEntry } from '../../types/resource'

vi.mock('../../services/auth.service')
vi.mock('../../services/hospitals.service')
vi.mock('../../services/resources.service')

const CATALOGUE: CatalogueEntry[] = [
  { resource_type: 'icu_bed', category: 'icu_beds', category_label: 'ICU beds', label: 'ICU beds', unit: 'beds', tracking_mode: 'count', description: 'Adult intensive care beds.', requires_custom_name: false },
  { resource_type: 'emergency_department', category: 'emergency_facilities', category_label: 'Emergency facilities', label: 'Emergency department', unit: 'facility', tracking_mode: 'status', description: 'Accepting patients?', requires_custom_name: false },
]

describe('Resources page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
    vi.mocked(resourcesService.getCatalogue).mockResolvedValue(CATALOGUE)
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(makeHospital())
  })

  it('shows freshness and verification as separate labels', async () => {
    vi.mocked(resourcesService.listMyResources).mockResolvedValue([
      makeResource({ freshness_status: 'fresh', verification_status: 'hospital_reported' }),
      makeResource({
        id: 'resource-ed',
        resource_type: 'emergency_department',
        category: 'emergency_facilities',
        tracking_mode: 'status',
        resource_name: 'Emergency department',
        operational_status: 'limited',
        total_quantity: 0,
        occupied_quantity: 0,
        reserved_quantity: 0,
        out_of_service_quantity: 0,
        available_quantity: 0,
        freshness_status: 'stale',
        verification_status: 'verified',
      }),
    ])
    renderApp('/hospital/resources')

    const icu = (await screen.findByRole('heading', { name: 'ICU beds', level: 3 })).closest('div.flex.flex-col') as HTMLElement
    expect(within(icu).getByText('Fresh')).toBeInTheDocument()
    expect(within(icu).getByText('Hospital reported')).toBeInTheDocument()
    expect(within(icu).queryByText('Verified')).not.toBeInTheDocument()
    expect(within(icu).getByRole('img', { name: '2 of 20 available' })).toBeInTheDocument()
    expect(within(icu).getByText(/15 occupied · 2 reserved · 1 out of service/)).toBeInTheDocument()

    const ed = screen.getByRole('heading', { name: 'Emergency department', level: 3 }).closest('div.flex.flex-col') as HTMLElement
    expect(within(ed).getByText('Stale')).toBeInTheDocument()
    expect(within(ed).getByText('Verified')).toBeInTheDocument()
    expect(within(ed).getByText('Limited')).toBeInTheDocument()
    // Screen readers hear which status is which.
    expect(within(ed).getByText('Data freshness:', { exact: false })).toBeInTheDocument()
  })

  it('updates availability with a live calculation, the version and a reason', async () => {
    const resource = makeResource()
    vi.mocked(resourcesService.listMyResources).mockResolvedValue([resource])
    vi.mocked(resourcesService.updateAvailability).mockResolvedValue({ ...resource, occupied_quantity: 16, available_quantity: 1, version: 4 })
    const user = userEvent.setup()
    renderApp('/hospital/resources')
    await user.click(await screen.findByRole('button', { name: 'Update availability of ICU beds' }))
    const dialog = screen.getByRole('dialog', { name: 'Update availability: ICU beds' })

    expect(within(dialog).getByRole('status')).toHaveTextContent('Available (calculated): 2 beds')
    const occupied = within(dialog).getByLabelText('Occupied / in use')
    await user.clear(occupied)
    await user.type(occupied, '19')
    expect(within(dialog).getByRole('status')).toHaveTextContent('cannot exceed the total')
    await user.clear(occupied)
    await user.type(occupied, '16')
    expect(within(dialog).getByRole('status')).toHaveTextContent('Available (calculated): 1 beds')

    await user.click(within(dialog).getByRole('button', { name: 'Save update' }))
    expect(within(dialog).getByText('Give a short reason (at least 3 characters).')).toBeInTheDocument()
    await user.type(within(dialog).getByLabelText('Reason for this update'), 'One admission')
    await user.click(within(dialog).getByRole('button', { name: 'Save update' }))

    expect(await screen.findByText('ICU beds updated: 1 available.')).toBeInTheDocument()
    expect(resourcesService.updateAvailability).toHaveBeenCalledWith('resource-icu', {
      version: 3,
      change_reason: 'One admission',
      total_quantity: 20,
      occupied_quantity: 16,
      reserved_quantity: 2,
      out_of_service_quantity: 1,
    })
    const payload = vi.mocked(resourcesService.updateAvailability).mock.calls[0][1]
    expect(payload).not.toHaveProperty('available_quantity')
  })

  it('explains a version conflict and reloads the latest values', async () => {
    vi.mocked(resourcesService.listMyResources).mockResolvedValue([makeResource()])
    vi.mocked(resourcesService.updateAvailability).mockRejectedValue(
      new ApiError('This resource was changed by someone else after you loaded it.', 409, 'resource_version_conflict'),
    )
    const user = userEvent.setup()
    renderApp('/hospital/resources')
    await user.click(await screen.findByRole('button', { name: 'Update availability of ICU beds' }))
    const dialog = screen.getByRole('dialog')
    await user.type(within(dialog).getByLabelText('Reason for this update'), 'Shift handover')
    await user.click(within(dialog).getByRole('button', { name: 'Save update' }))

    expect(await within(dialog).findByText('Someone else updated this resource')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Load the latest values' }))
    expect(await screen.findByText('The latest values were loaded. Apply your change again.')).toBeInTheDocument()
    await waitFor(() => expect(resourcesService.listMyResources).toHaveBeenCalledTimes(2))
  })

  it('adds a facility tracked by status instead of a count', async () => {
    vi.mocked(resourcesService.listMyResources).mockResolvedValue([])
    vi.mocked(resourcesService.createResource).mockResolvedValue(
      makeResource({ resource_name: 'Emergency department', tracking_mode: 'status' }),
    )
    const user = userEvent.setup()
    renderApp('/hospital/resources')
    expect(await screen.findByText('No resources yet')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add resource' }))
    const dialog = screen.getByRole('dialog', { name: 'Add resource' })
    await user.selectOptions(within(dialog).getByLabelText('Resource type'), 'emergency_department')
    expect(within(dialog).queryByLabelText('Total')).not.toBeInTheDocument()
    await user.selectOptions(within(dialog).getByLabelText('Operational status'), 'limited')
    await user.click(within(dialog).getByRole('button', { name: 'Add resource' }))

    expect(await screen.findByText('Emergency department was added.')).toBeInTheDocument()
    expect(resourcesService.createResource).toHaveBeenCalledWith({
      resource_type: 'emergency_department',
      resource_name: undefined,
      description: null,
      operational_status: 'limited',
    })
  })

  it('offers verification only to approved hospitals', async () => {
    vi.mocked(resourcesService.listMyResources).mockResolvedValue([makeResource()])
    vi.mocked(hospitalsService.getMyHospital).mockResolvedValue(makeHospital({ verification_status: 'pending' }))
    renderApp('/hospital/resources')
    expect(await screen.findByText(/can be requested after your hospital is approved/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Request verification/ })).not.toBeInTheDocument()
  })
})

describe('Resource history page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
    vi.mocked(resourcesService.listMyResources).mockResolvedValue([makeResource()])
  })

  it('shows old and new values, who and why, with pagination and filters', async () => {
    vi.mocked(resourcesService.getResourceHistory).mockResolvedValue(
      page([makeHistoryEntry()], { total: 25, pages: 2 }),
    )
    const user = userEvent.setup()
    renderApp('/hospital/resources/history')
    const table = await screen.findByRole('table', { name: 'Resource change history' })
    const row = within(table).getAllByRole('row')[1]
    expect(within(row).getByText('ICU beds')).toBeInTheDocument()
    expect(within(row).getByText('One admission')).toBeInTheDocument()
    expect(within(row).getByText('Asha Kulkarni')).toBeInTheDocument()
    expect(within(row).getByText('3')).toHaveClass('line-through') // previous available
    expect(screen.getByText('Page 1 of 2 · 25 changes')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Next/ }))
    await waitFor(() =>
      expect(resourcesService.getResourceHistory).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 })),
    )
    await user.selectOptions(screen.getByLabelText('Resource'), 'resource-icu')
    await waitFor(() =>
      expect(resourcesService.getResourceHistory).toHaveBeenLastCalledWith(
        expect.objectContaining({ resource_id: 'resource-icu', page: 1 }),
      ),
    )
  })

  it('shows an empty state', async () => {
    vi.mocked(resourcesService.getResourceHistory).mockResolvedValue(page([]))
    renderApp('/hospital/resources/history')
    expect(await screen.findByText('No changes recorded yet')).toBeInTheDocument()
  })
})
