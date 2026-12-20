import { useRef, useState, type FormEvent } from 'react'
import { HospitalDetailsFields } from '../../components/hospital/HospitalDetailsFields'
import {
  formFromHospital,
  hospitalPayload,
  validateHospitalForm,
  type HospitalField,
  type HospitalFormValues,
} from '../../components/hospital/hospitalForm'
import { HospitalStatusAlert } from '../../components/hospital/HospitalStatusAlert'
import { HospitalStatusBadge, SyntheticBadge } from '../../components/hospital/StatusBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { toApiError } from '../../services/api'
import { getMyHospital, updateMyHospital } from '../../services/hospitals.service'
import type { HospitalPrivate, HospitalUpdatePayload } from '../../types/hospital'
import { formatDateTime } from '../../utils/format'
import { focusFirstInvalid, serverFieldErrors } from '../../utils/forms'

/** Only the fields that actually changed are sent (PATCH). */
function changedFields(hospital: HospitalPrivate, values: HospitalFormValues): HospitalUpdatePayload {
  const next = hospitalPayload(values)
  const changes: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(next)) {
    if (key === 'registration_number') continue
    if (value !== hospital[key as keyof HospitalPrivate]) changes[key] = value
  }
  if ('latitude' in changes || 'longitude' in changes) {
    changes.latitude = next.latitude
    changes.longitude = next.longitude
  }
  return changes as HospitalUpdatePayload
}

export default function HospitalProfilePage() {
  const { data: hospital, error, loading, reload, setData } = useAsyncData(getMyHospital, [])
  const formRef = useRef<HTMLFormElement>(null)
  // null = untouched: the form shows the hospital's current values.
  const [edited, setEdited] = useState<HospitalFormValues | null>(null)
  const [errors, setErrors] = useState<Partial<Record<HospitalField, string>>>({})
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)

  if (loading && !hospital) return <LoadingBlock label="Loading hospital profile…" />
  if (error) return <ErrorBlock error={error} onRetry={reload} />
  if (!hospital) return null
  const values = edited ?? formFromHospital(hospital)

  const editable = hospital.profile_editable

  function onChange<F extends HospitalField>(field: F, value: HospitalFormValues[F]) {
    setEdited((current) => ({ ...(current ?? values), [field]: value }))
    setErrors((current) => {
      if (!(field in current)) return current
      const next = { ...current }
      delete next[field]
      return next
    })
    setMessage(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!hospital) return
    const nextErrors = validateHospitalForm(values)
    setErrors(nextErrors)
    if (Object.keys(nextErrors).length > 0) {
      focusFirstInvalid(formRef.current)
      return
    }
    const changes = changedFields(hospital, values)
    if (Object.keys(changes).length === 0) {
      setMessage({ tone: 'success', text: 'Nothing changed.' })
      return
    }
    setSaving(true)
    try {
      const updated = await updateMyHospital(changes)
      setData(updated)
      setEdited(null)
      setMessage({ tone: 'success', text: 'Hospital profile saved.' })
    } catch (caught) {
      const apiError = toApiError(caught)
      setErrors(serverFieldErrors(apiError) as Partial<Record<HospitalField, string>>)
      setMessage({ tone: 'error', text: apiError.message })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Hospital profile"
        badges={
          <>
            <HospitalStatusBadge status={hospital.verification_status} />
            {hospital.is_simulated && <SyntheticBadge />}
          </>
        }
        description="Patients see these details (except the registration number and official email) once your hospital is approved."
      />
      <HospitalStatusAlert hospital={hospital} />

      <Card className="grid gap-4 p-5 text-sm sm:grid-cols-3">
        <div>
          <p className="text-slate-500">Registration number</p>
          <p className="font-medium text-slate-900">{hospital.registration_number}</p>
        </div>
        <div>
          <p className="text-slate-500">Submitted</p>
          <p className="font-medium text-slate-900">{formatDateTime(hospital.submitted_at)}</p>
        </div>
        <div>
          <p className="text-slate-500">Verified</p>
          <p className="font-medium text-slate-900">{formatDateTime(hospital.verified_at)}</p>
        </div>
      </Card>

      <Card className="p-5 sm:p-6">
        <form ref={formRef} noValidate onSubmit={handleSubmit} className="space-y-6">
          {!editable && (
            <Alert tone="info">
              {hospital.verification_status === 'under_review'
                ? 'Editing is paused while your hospital is under review.'
                : 'This profile can no longer be edited.'}
            </Alert>
          )}
          {editable && !hospital.identity_editable && (
            <Alert tone="info">
              Name, type and ownership were verified and are locked. Contact details, address,
              location and services can still be updated.
            </Alert>
          )}
          <HospitalDetailsFields
            values={values}
            errors={errors}
            onChange={onChange}
            showRegistrationNumber={false}
            identityLocked={!hospital.identity_editable}
            disabled={!editable}
          />
          {message && <Alert tone={message.tone}>{message.text}</Alert>}
          {editable && (
            <div className="flex justify-end">
              <Button type="submit" loading={saving} loadingText="Saving…">
                Save changes
              </Button>
            </div>
          )}
        </form>
      </Card>
    </div>
  )
}
