import { Pencil, Plus, Power, PowerOff, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { SelectField } from '../../components/form/SelectField'
import { TextField } from '../../components/form/TextField'
import { ActiveBadge, SpecialistAvailabilityBadge } from '../../components/hospital/StatusBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { Modal } from '../../components/ui/Modal'
import { PageHeader } from '../../components/ui/PageHeader'
import { Pagination } from '../../components/ui/Pagination'
import { useAsyncData } from '../../hooks/useAsyncData'
import { toApiError } from '../../services/api'
import { listDepartments } from '../../services/departments.service'
import {
  createSpecialist,
  deleteSpecialist,
  listSpecialists,
  updateSpecialist,
} from '../../services/specialists.service'
import {
  AVAILABILITY_LABELS,
  type Department,
  type Specialist,
  type SpecialistAvailability,
  type SpecialistPayload,
} from '../../types/hospital'
import { formatFee } from '../../utils/format'
import { serverFieldErrors } from '../../utils/forms'
import { isValidPhone } from '../../utils/validation'

type Field =
  | 'department_id'
  | 'full_name'
  | 'specialization'
  | 'qualification'
  | 'experience_years'
  | 'consultation_fee'
  | 'phone'

function SpecialistForm({
  specialist,
  departments,
  onSaved,
  onCancel,
}: {
  specialist: Specialist | null
  departments: Department[]
  onSaved: (specialist: Specialist) => void
  onCancel: () => void
}) {
  const active = departments.filter((d) => d.is_active)
  const [values, setValues] = useState({
    department_id: specialist?.department_id ?? active[0]?.id ?? '',
    full_name: specialist?.full_name ?? '',
    specialization: specialist?.specialization ?? '',
    qualification: specialist?.qualification ?? '',
    experience_years: specialist ? String(specialist.experience_years) : '',
    consultation_fee: specialist?.consultation_fee ?? '',
    phone: specialist?.phone ?? '',
    availability_status: specialist?.availability_status ?? ('off_duty' as SpecialistAvailability),
  })
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({})
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  function set(field: keyof typeof values, value: string) {
    setValues((current) => ({ ...current, [field]: value }))
    setErrors((current) => ({ ...current, [field]: undefined }))
  }

  function validate(): Partial<Record<Field, string>> {
    const next: Partial<Record<Field, string>> = {}
    if (!values.department_id) next.department_id = 'Choose a department.'
    if (values.full_name.trim().length < 2) next.full_name = 'Enter the full name.'
    if (values.specialization.trim().length < 2) next.specialization = 'Enter the specialization.'
    if (values.qualification.trim().length < 2) next.qualification = 'Enter the qualification.'
    const years = Number(values.experience_years)
    if (values.experience_years === '' || !Number.isInteger(years) || years < 0 || years > 70)
      next.experience_years = 'Enter whole years between 0 and 70.'
    if (values.consultation_fee !== '' && !/^\d{1,8}(\.\d{1,2})?$/.test(String(values.consultation_fee)))
      next.consultation_fee = 'Enter an amount like 500 or 750.50.'
    if (values.phone.trim() && !isValidPhone(values.phone)) next.phone = 'Enter a valid phone number.'
    return next
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const nextErrors = validate()
    setErrors(nextErrors)
    if (Object.values(nextErrors).some(Boolean)) return
    const payload: SpecialistPayload = {
      department_id: values.department_id,
      full_name: values.full_name.trim(),
      specialization: values.specialization.trim(),
      qualification: values.qualification.trim(),
      experience_years: Number(values.experience_years),
      consultation_fee: values.consultation_fee === '' ? null : String(values.consultation_fee),
      phone: values.phone.trim() || null,
      availability_status: values.availability_status,
    }
    setSaving(true)
    setError(null)
    try {
      onSaved(specialist ? await updateSpecialist(specialist.id, payload) : await createSpecialist(payload))
    } catch (caught) {
      const apiError = toApiError(caught)
      if (apiError.code === 'invalid_department') setErrors({ department_id: apiError.message })
      else if (apiError.code === 'validation_error') setErrors(serverFieldErrors(apiError))
      else setError(apiError.message)
      setSaving(false)
    }
  }

  return (
    <Modal title={specialist ? 'Edit specialist' : 'Add specialist'} onClose={onCancel} wide>
      {active.length === 0 ? (
        <Alert tone="info">
          Add an active department first.{' '}
          <Link to="/hospital/departments" className="font-semibold underline">
            Go to departments
          </Link>
        </Alert>
      ) : (
        <form noValidate onSubmit={handleSubmit} className="space-y-4">
          {error && <Alert tone="error">{error}</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField label="Full name" value={values.full_name} onChange={(e) => set('full_name', e.target.value)} error={errors.full_name} />
            <SelectField label="Department" value={values.department_id} onChange={(e) => set('department_id', e.target.value)} error={errors.department_id}>
              {active.map((department) => (
                <option key={department.id} value={department.id}>
                  {department.name}
                </option>
              ))}
            </SelectField>
            <TextField label="Specialization" value={values.specialization} onChange={(e) => set('specialization', e.target.value)} error={errors.specialization} placeholder="e.g. Interventional cardiology" />
            <TextField label="Qualification" value={values.qualification} onChange={(e) => set('qualification', e.target.value)} error={errors.qualification} placeholder="e.g. MBBS, MD" />
            <TextField label="Experience (years)" inputMode="numeric" value={values.experience_years} onChange={(e) => set('experience_years', e.target.value)} error={errors.experience_years} />
            <TextField label="Consultation fee in ₹ (optional)" inputMode="decimal" value={values.consultation_fee} onChange={(e) => set('consultation_fee', e.target.value)} error={errors.consultation_fee} />
            <TextField label="Phone (optional, private)" type="tel" value={values.phone} onChange={(e) => set('phone', e.target.value)} error={errors.phone} hint="Visible to your hospital's administrators only." />
            <SelectField label="Availability" value={values.availability_status} onChange={(e) => set('availability_status', e.target.value)}>
              {Object.entries(AVAILABILITY_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </SelectField>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={onCancel} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" loading={saving} loadingText="Saving…">
              {specialist ? 'Save changes' : 'Add specialist'}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  )
}

type Pending = { kind: 'toggle' | 'delete'; specialist: Specialist }

export default function SpecialistsPage() {
  const [departmentId, setDepartmentId] = useState('')
  const [availability, setAvailability] = useState<SpecialistAvailability | ''>('')
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(1)
  const departments = useAsyncData(() => listDepartments(), [])
  const specialists = useAsyncData(
    () =>
      listSpecialists({
        department_id: departmentId || undefined,
        availability_status: availability || undefined,
        q: query.trim() || undefined,
        page,
        page_size: 20,
      }),
    [departmentId, availability, query, page],
  )
  const [editing, setEditing] = useState<Specialist | 'new' | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  async function quickAvailability(specialist: Specialist, status: SpecialistAvailability) {
    setNotice(null)
    try {
      await updateSpecialist(specialist.id, { availability_status: status })
      setNotice(`${specialist.full_name} is now ${AVAILABILITY_LABELS[status].toLowerCase()}.`)
      specialists.reload()
    } catch (caught) {
      setNotice(null)
      setActionError(toApiError(caught).message)
    }
  }

  async function confirmPending() {
    if (!pending) return
    setBusy(true)
    setActionError(null)
    try {
      if (pending.kind === 'delete') await deleteSpecialist(pending.specialist.id)
      else await updateSpecialist(pending.specialist.id, { is_active: !pending.specialist.is_active })
      setNotice(`${pending.specialist.full_name} was updated.`)
      setPending(null)
      specialists.reload()
    } catch (caught) {
      setActionError(toApiError(caught).message)
    } finally {
      setBusy(false)
    }
  }

  const resetPage = <T,>(setter: (value: T) => void) => (value: T) => {
    setter(value)
    setPage(1)
  }

  return (
    <div>
      <PageHeader
        title="Specialists"
        description="Doctors and specialists by department. Phone numbers stay private; patients see name, specialization, qualification, experience, fee and availability."
        actions={
          <Button onClick={() => setEditing('new')} disabled={!departments.data}>
            <Plus className="size-4" aria-hidden="true" />
            Add specialist
          </Button>
        }
      />

      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <SelectField label="Department" value={departmentId} onChange={(e) => resetPage(setDepartmentId)(e.target.value)}>
          <option value="">All departments</option>
          {(departments.data ?? []).map((department) => (
            <option key={department.id} value={department.id}>
              {department.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Availability"
          value={availability}
          onChange={(e) => resetPage(setAvailability)(e.target.value as SpecialistAvailability | '')}
        >
          <option value="">Any availability</option>
          {Object.entries(AVAILABILITY_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </SelectField>
        <TextField label="Search" type="search" value={query} onChange={(e) => resetPage(setQuery)(e.target.value)} placeholder="Name or specialization" />
      </div>

      {notice && (
        <Alert tone="success" className="mb-4">
          {notice}
        </Alert>
      )}
      {actionError && !pending && (
        <Alert tone="error" className="mb-4">
          {actionError}
        </Alert>
      )}

      {specialists.loading && !specialists.data ? (
        <LoadingBlock label="Loading specialists…" />
      ) : specialists.error ? (
        <ErrorBlock error={specialists.error} onRetry={specialists.reload} />
      ) : !specialists.data || specialists.data.items.length === 0 ? (
        <EmptyBlock title={departmentId || availability || query ? 'No specialists match these filters' : 'No specialists yet'}>
          {!(departmentId || availability || query) && 'Add the doctors who work in your departments.'}
        </EmptyBlock>
      ) : (
        <div className="space-y-4">
          <Card className="overflow-hidden">
            <ul className="divide-y divide-slate-100">
              {specialists.data.items.map((specialist) => (
                <li key={specialist.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="font-semibold text-slate-900">{specialist.full_name}</h2>
                      <SpecialistAvailabilityBadge status={specialist.availability_status} />
                      {!specialist.is_active && <ActiveBadge active={false} />}
                    </div>
                    <p className="mt-0.5 text-sm text-slate-600">
                      {specialist.specialization} · {specialist.department_name} · {specialist.qualification}
                    </p>
                    <p className="text-sm text-slate-500">
                      {specialist.experience_years} years · Fee {formatFee(specialist.consultation_fee)}
                      {specialist.phone && ` · ${specialist.phone}`}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-end gap-2">
                    <label className="text-xs text-slate-500">
                      <span className="sr-only">Availability of {specialist.full_name}</span>
                      <select
                        aria-label={`Availability of ${specialist.full_name}`}
                        value={specialist.availability_status}
                        onChange={(e) => quickAvailability(specialist, e.target.value as SpecialistAvailability)}
                        disabled={!specialist.is_active}
                        className="rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm text-slate-800"
                      >
                        {Object.entries(AVAILABILITY_LABELS).map(([value, label]) => (
                          <option key={value} value={value}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <Button variant="secondary" onClick={() => setEditing(specialist)} aria-label={`Edit ${specialist.full_name}`}>
                      <Pencil className="size-4" aria-hidden="true" />
                      Edit
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setActionError(null)
                        setPending({ kind: 'toggle', specialist })
                      }}
                      aria-label={`${specialist.is_active ? 'Deactivate' : 'Activate'} ${specialist.full_name}`}
                    >
                      {specialist.is_active ? <PowerOff className="size-4" aria-hidden="true" /> : <Power className="size-4" aria-hidden="true" />}
                      {specialist.is_active ? 'Deactivate' : 'Activate'}
                    </Button>
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setActionError(null)
                        setPending({ kind: 'delete', specialist })
                      }}
                      aria-label={`Delete ${specialist.full_name}`}
                    >
                      <Trash2 className="size-4" aria-hidden="true" />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
          <Pagination
            page={specialists.data.page}
            pages={specialists.data.pages}
            total={specialists.data.total}
            onPage={setPage}
            label="specialists"
          />
        </div>
      )}

      {editing && departments.data && (
        <SpecialistForm
          specialist={editing === 'new' ? null : editing}
          departments={departments.data}
          onCancel={() => setEditing(null)}
          onSaved={(saved) => {
            setNotice(`${saved.full_name} was saved.`)
            setEditing(null)
            specialists.reload()
          }}
        />
      )}

      {pending && (
        <ConfirmDialog
          title={
            pending.kind === 'delete'
              ? `Delete ${pending.specialist.full_name}?`
              : `${pending.specialist.is_active ? 'Deactivate' : 'Activate'} ${pending.specialist.full_name}?`
          }
          confirmLabel={pending.kind === 'delete' ? 'Delete specialist' : pending.specialist.is_active ? 'Deactivate' : 'Activate'}
          tone={pending.kind === 'delete' ? 'danger' : 'primary'}
          busy={busy}
          error={actionError}
          onConfirm={confirmPending}
          onCancel={() => setPending(null)}
        >
          {pending.kind === 'delete'
            ? 'The specialist is removed from your hospital and from patient views.'
            : pending.specialist.is_active
              ? 'Inactive specialists are hidden from patients.'
              : 'The specialist must belong to an active department.'}
        </ConfirmDialog>
      )}
    </div>
  )
}
