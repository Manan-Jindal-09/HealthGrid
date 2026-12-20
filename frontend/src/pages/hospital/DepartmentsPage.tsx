import { Pencil, Plus, Power, PowerOff, Search, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { TextAreaField } from '../../components/form/TextAreaField'
import { TextField } from '../../components/form/TextField'
import { ActiveBadge } from '../../components/hospital/StatusBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { Modal } from '../../components/ui/Modal'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { toApiError } from '../../services/api'
import {
  createDepartment,
  deleteDepartment,
  listDepartments,
  updateDepartment,
} from '../../services/departments.service'
import type { Department } from '../../types/hospital'

function DepartmentForm({
  department,
  onSaved,
  onCancel,
}: {
  department: Department | null
  onSaved: (department: Department) => void
  onCancel: () => void
}) {
  const [name, setName] = useState(department?.name ?? '')
  const [location, setLocation] = useState(department?.floor_or_location ?? '')
  const [description, setDescription] = useState(department?.description ?? '')
  const [nameError, setNameError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (name.trim().length < 2) {
      setNameError('Enter a department name (at least 2 characters).')
      return
    }
    setSaving(true)
    setError(null)
    const payload = {
      name: name.trim(),
      floor_or_location: location.trim() || null,
      description: description.trim() || null,
    }
    try {
      onSaved(department ? await updateDepartment(department.id, payload) : await createDepartment(payload))
    } catch (caught) {
      const apiError = toApiError(caught)
      if (apiError.code === 'department_name_taken') setNameError(apiError.message)
      else setError(apiError.message)
      setSaving(false)
    }
  }

  return (
    <Modal title={department ? 'Edit department' : 'Add department'} onClose={onCancel}>
      <form noValidate onSubmit={handleSubmit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        <TextField
          label="Department name"
          value={name}
          onChange={(event) => {
            setName(event.target.value)
            setNameError(undefined)
          }}
          error={nameError}
          placeholder="e.g. Cardiology"
          maxLength={100}
        />
        <TextField
          label="Floor or location (optional)"
          value={location}
          onChange={(event) => setLocation(event.target.value)}
          placeholder="e.g. Block B, 2nd floor"
          maxLength={120}
        />
        <TextAreaField
          label="Description (optional)"
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          maxLength={1000}
        />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel} disabled={saving}>
            Cancel
          </Button>
          <Button type="submit" loading={saving} loadingText="Saving…">
            {department ? 'Save changes' : 'Add department'}
          </Button>
        </div>
      </form>
    </Modal>
  )
}

type Pending = { kind: 'toggle' | 'delete'; department: Department }

export default function DepartmentsPage() {
  const [query, setQuery] = useState('')
  const { data, error, loading, reload } = useAsyncData(() => listDepartments({ q: query.trim() || undefined }), [query])
  const [editing, setEditing] = useState<Department | 'new' | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  async function confirmPending() {
    if (!pending) return
    setBusy(true)
    setActionError(null)
    const { kind, department } = pending
    try {
      if (kind === 'delete') {
        await deleteDepartment(department.id)
        setNotice(`${department.name} was deleted.`)
      } else {
        const updated = await updateDepartment(department.id, { is_active: !department.is_active })
        setNotice(`${updated.name} is now ${updated.is_active ? 'active' : 'inactive'}.`)
      }
      setPending(null)
      reload()
    } catch (caught) {
      setActionError(toApiError(caught).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <PageHeader
        title="Departments"
        description="Departments group your specialists. Inactive departments are hidden from patients."
        actions={
          <Button onClick={() => setEditing('new')}>
            <Plus className="size-4" aria-hidden="true" />
            Add department
          </Button>
        }
      />

      <div className="mb-4 max-w-sm">
        <TextField
          label="Search departments"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          trailing={<Search className="mr-2 size-4 text-slate-400" aria-hidden="true" />}
        />
      </div>

      {notice && (
        <Alert tone="success" className="mb-4">
          {notice}
        </Alert>
      )}

      {loading && !data ? (
        <LoadingBlock label="Loading departments…" />
      ) : error ? (
        <ErrorBlock error={error} onRetry={reload} />
      ) : !data || data.length === 0 ? (
        <EmptyBlock
          title={query ? 'No departments match your search' : 'No departments yet'}
          action={!query && <Button onClick={() => setEditing('new')}>Add your first department</Button>}
        >
          {!query && 'Add departments such as Emergency, Cardiology or ICU, then add specialists to them.'}
        </EmptyBlock>
      ) : (
        <Card className="overflow-hidden">
          <ul className="divide-y divide-slate-100">
            {data.map((department) => (
              <li key={department.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-semibold text-slate-900">{department.name}</h2>
                    <ActiveBadge active={department.is_active} />
                  </div>
                  <p className="mt-0.5 text-sm text-slate-600">
                    {department.floor_or_location ?? 'Location not set'} · {department.active_specialist_count}{' '}
                    active specialist{department.active_specialist_count === 1 ? '' : 's'}
                    {department.specialist_count > department.active_specialist_count &&
                      ` (${department.specialist_count} in total)`}
                  </p>
                  {department.description && <p className="mt-1 text-sm text-slate-500">{department.description}</p>}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" onClick={() => setEditing(department)} aria-label={`Edit ${department.name}`}>
                    <Pencil className="size-4" aria-hidden="true" />
                    Edit
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setActionError(null)
                      setPending({ kind: 'toggle', department })
                    }}
                    aria-label={`${department.is_active ? 'Deactivate' : 'Activate'} ${department.name}`}
                  >
                    {department.is_active ? (
                      <PowerOff className="size-4" aria-hidden="true" />
                    ) : (
                      <Power className="size-4" aria-hidden="true" />
                    )}
                    {department.is_active ? 'Deactivate' : 'Activate'}
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => {
                      setActionError(null)
                      setPending({ kind: 'delete', department })
                    }}
                    aria-label={`Delete ${department.name}`}
                  >
                    <Trash2 className="size-4" aria-hidden="true" />
                    Delete
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}

      {editing && (
        <DepartmentForm
          department={editing === 'new' ? null : editing}
          onCancel={() => setEditing(null)}
          onSaved={(saved) => {
            setNotice(`${saved.name} was saved.`)
            setEditing(null)
            reload()
          }}
        />
      )}

      {pending && (
        <ConfirmDialog
          title={
            pending.kind === 'delete'
              ? `Delete ${pending.department.name}?`
              : `${pending.department.is_active ? 'Deactivate' : 'Activate'} ${pending.department.name}?`
          }
          confirmLabel={pending.kind === 'delete' ? 'Delete department' : pending.department.is_active ? 'Deactivate' : 'Activate'}
          tone={pending.kind === 'delete' ? 'danger' : 'primary'}
          busy={busy}
          error={actionError}
          onConfirm={confirmPending}
          onCancel={() => setPending(null)}
        >
          {pending.kind === 'delete'
            ? 'The department is removed from your hospital. Departments with active specialists cannot be deleted.'
            : pending.department.is_active
              ? 'Inactive departments are hidden from patients. Departments with active specialists cannot be deactivated.'
              : 'The department becomes visible to patients again once your hospital is approved.'}
        </ConfirmDialog>
      )}
    </div>
  )
}
