import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../../services/api'
import * as departmentsService from '../../services/departments.service'
import * as specialistsService from '../../services/specialists.service'
import { makeDepartment, makeSpecialist, page } from '../../test/fixtures'
import { renderApp, signInAs } from '../../test/utils'

vi.mock('../../services/auth.service')
vi.mock('../../services/departments.service')
vi.mock('../../services/specialists.service')

describe('Departments page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
  })

  it('lists departments with specialist counts and status', async () => {
    vi.mocked(departmentsService.listDepartments).mockResolvedValue([
      makeDepartment(),
      makeDepartment({ id: 'dept-neuro', name: 'Neurology', is_active: false, active_specialist_count: 0, specialist_count: 0 }),
    ])
    renderApp('/hospital/departments')
    expect(await screen.findByRole('heading', { name: 'Cardiology' })).toBeInTheDocument()
    expect(screen.getByText(/2\s+active specialists/)).toBeInTheDocument()
    expect(screen.getByText('Inactive')).toBeInTheDocument()
  })

  it('shows an empty state with a call to action', async () => {
    vi.mocked(departmentsService.listDepartments).mockResolvedValue([])
    renderApp('/hospital/departments')
    expect(await screen.findByText('No departments yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add your first department' })).toBeInTheDocument()
  })

  it('adds a department and shows a duplicate-name error from the server', async () => {
    vi.mocked(departmentsService.listDepartments).mockResolvedValue([])
    vi.mocked(departmentsService.createDepartment)
      .mockRejectedValueOnce(new ApiError('Your hospital already has a department with this name.', 409, 'department_name_taken'))
      .mockResolvedValueOnce(makeDepartment({ name: 'Oncology' }))
    const user = userEvent.setup()
    renderApp('/hospital/departments')
    await user.click(await screen.findByRole('button', { name: 'Add department' }))
    const dialog = screen.getByRole('dialog', { name: 'Add department' })
    await user.click(within(dialog).getByRole('button', { name: 'Add department' }))
    expect(within(dialog).getByText('Enter a department name (at least 2 characters).')).toBeInTheDocument()

    await user.type(within(dialog).getByLabelText('Department name'), 'Cardiology')
    await user.click(within(dialog).getByRole('button', { name: 'Add department' }))
    expect(await within(dialog).findByText(/already has a department/)).toBeInTheDocument()

    await user.clear(within(dialog).getByLabelText('Department name'))
    await user.type(within(dialog).getByLabelText('Department name'), 'Oncology')
    await user.click(within(dialog).getByRole('button', { name: 'Add department' }))
    expect(await screen.findByText('Oncology was saved.')).toBeInTheDocument()
    expect(departmentsService.createDepartment).toHaveBeenLastCalledWith({ name: 'Oncology', floor_or_location: null, description: null })
  })

  it('confirms deactivation and reports the active-specialist rule', async () => {
    vi.mocked(departmentsService.listDepartments).mockResolvedValue([makeDepartment()])
    vi.mocked(departmentsService.updateDepartment).mockRejectedValue(
      new ApiError('This department has 2 active specialist(s).', 409, 'department_has_active_specialists'),
    )
    const user = userEvent.setup()
    renderApp('/hospital/departments')
    await user.click(await screen.findByRole('button', { name: 'Deactivate Cardiology' }))
    const dialog = screen.getByRole('dialog', { name: 'Deactivate Cardiology?' })
    await user.click(within(dialog).getByRole('button', { name: 'Deactivate' }))
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('2 active specialist')
    expect(departmentsService.updateDepartment).toHaveBeenCalledWith('dept-cardio', { is_active: false })
  })
})

describe('Specialists page', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    signInAs('hospital_admin')
    vi.mocked(departmentsService.listDepartments).mockResolvedValue([
      makeDepartment(),
      makeDepartment({ id: 'dept-neuro', name: 'Neurology' }),
    ])
  })

  it('filters by department and availability', async () => {
    vi.mocked(specialistsService.listSpecialists).mockResolvedValue(page([makeSpecialist()]))
    const user = userEvent.setup()
    renderApp('/hospital/specialists')
    expect(await screen.findByRole('heading', { name: 'Dr. Meera Iyer' })).toBeInTheDocument()
    expect(screen.getByText((_, element) => element?.textContent === 'Availability: On call')).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Department'), 'dept-neuro')
    await user.selectOptions(screen.getByLabelText('Availability'), 'on_duty')
    await waitFor(() =>
      expect(specialistsService.listSpecialists).toHaveBeenLastCalledWith(
        expect.objectContaining({ department_id: 'dept-neuro', availability_status: 'on_duty', page: 1 }),
      ),
    )
  })

  it('creates a specialist in a chosen department with validation', async () => {
    vi.mocked(specialistsService.listSpecialists).mockResolvedValue(page([]))
    vi.mocked(specialistsService.createSpecialist).mockResolvedValue(makeSpecialist({ full_name: 'Dr. Arjun Rao' }))
    const user = userEvent.setup()
    renderApp('/hospital/specialists')
    expect(await screen.findByText('No specialists yet')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add specialist' }))
    const dialog = screen.getByRole('dialog', { name: 'Add specialist' })

    await user.type(within(dialog).getByLabelText('Full name'), 'Dr. Arjun Rao')
    await user.selectOptions(within(dialog).getByLabelText('Department'), 'dept-neuro')
    await user.type(within(dialog).getByLabelText('Specialization'), 'Neurology')
    await user.type(within(dialog).getByLabelText('Qualification'), 'MBBS, DM')
    await user.type(within(dialog).getByLabelText('Experience (years)'), '99')
    await user.click(within(dialog).getByRole('button', { name: 'Add specialist' }))
    expect(within(dialog).getByText('Enter whole years between 0 and 70.')).toBeInTheDocument()

    await user.clear(within(dialog).getByLabelText('Experience (years)'))
    await user.type(within(dialog).getByLabelText('Experience (years)'), '9')
    await user.selectOptions(within(dialog).getByLabelText('Availability'), 'on_duty')
    await user.click(within(dialog).getByRole('button', { name: 'Add specialist' }))
    expect(await screen.findByText('Dr. Arjun Rao was saved.')).toBeInTheDocument()
    expect(specialistsService.createSpecialist).toHaveBeenCalledWith(
      expect.objectContaining({ department_id: 'dept-neuro', experience_years: 9, availability_status: 'on_duty', consultation_fee: null }),
    )
  })
})
