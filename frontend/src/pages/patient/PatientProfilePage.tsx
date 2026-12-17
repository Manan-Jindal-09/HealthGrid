import { Crosshair, ShieldCheck } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { SelectField } from '../../components/form/SelectField'
import { TextAreaField } from '../../components/form/TextAreaField'
import { TextField } from '../../components/form/TextField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useAuth } from '../../hooks/useAuth'
import { useGeolocation } from '../../hooks/useGeolocation'
import { toApiError } from '../../services/api'
import { getMyProfile, updateMyProfile } from '../../services/patients.service'
import {
  BLOOD_GROUPS,
  COMPLETION_LABELS,
  SEX_LABELS,
  type PatientProfile,
  type PatientProfileUpdate,
} from '../../types/patient'
import { serverFieldErrors } from '../../utils/forms'
import { isValidPhone } from '../../utils/validation'

type Values = Record<
  | 'full_name'
  | 'phone'
  | 'date_of_birth'
  | 'sex'
  | 'blood_group'
  | 'address_line'
  | 'city'
  | 'state'
  | 'postal_code'
  | 'emergency_contact_name'
  | 'emergency_contact_phone'
  | 'medical_notes'
  | 'latitude'
  | 'longitude',
  string
>

function fromProfile(profile: PatientProfile): Values {
  return {
    full_name: profile.full_name,
    phone: profile.phone ?? '',
    date_of_birth: profile.date_of_birth ?? '',
    sex: profile.sex ?? '',
    blood_group: profile.blood_group ?? '',
    address_line: profile.address_line ?? '',
    city: profile.city ?? '',
    state: profile.state ?? '',
    postal_code: profile.postal_code ?? '',
    emergency_contact_name: profile.emergency_contact_name ?? '',
    emergency_contact_phone: profile.emergency_contact_phone ?? '',
    medical_notes: profile.medical_notes ?? '',
    latitude: profile.default_location ? String(profile.default_location.latitude) : '',
    longitude: profile.default_location ? String(profile.default_location.longitude) : '',
  }
}

function validate(values: Values): Partial<Record<keyof Values, string>> {
  const errors: Partial<Record<keyof Values, string>> = {}
  if (values.full_name.trim().length < 2) errors.full_name = 'Enter your full name.'
  if (values.phone.trim() && !isValidPhone(values.phone)) errors.phone = 'Enter a valid phone number.'
  if (values.emergency_contact_phone.trim() && !isValidPhone(values.emergency_contact_phone))
    errors.emergency_contact_phone = 'Enter a valid phone number.'
  if (values.date_of_birth && values.date_of_birth > new Date().toISOString().slice(0, 10))
    errors.date_of_birth = 'Date of birth cannot be in the future.'
  if (values.postal_code.trim() && !/^[A-Za-z0-9 -]{3,16}$/.test(values.postal_code.trim()))
    errors.postal_code = 'Enter a valid postal code.'
  const hasLat = values.latitude.trim() !== ''
  const hasLng = values.longitude.trim() !== ''
  if (hasLat !== hasLng) errors.latitude = 'Enter both latitude and longitude, or neither.'
  if (hasLat && (Number.isNaN(Number(values.latitude)) || Math.abs(Number(values.latitude)) > 90))
    errors.latitude = 'Latitude must be between -90 and 90.'
  if (hasLng && (Number.isNaN(Number(values.longitude)) || Math.abs(Number(values.longitude)) > 180))
    errors.longitude = 'Longitude must be between -180 and 180.'
  return errors
}

function toPayload(values: Values): PatientProfileUpdate {
  const optional = (value: string) => (value.trim() ? value.trim() : null)
  return {
    full_name: values.full_name.trim(),
    phone: optional(values.phone),
    date_of_birth: optional(values.date_of_birth),
    sex: (optional(values.sex) as PatientProfileUpdate['sex']) ?? null,
    blood_group: (optional(values.blood_group) as PatientProfileUpdate['blood_group']) ?? null,
    address_line: optional(values.address_line),
    city: optional(values.city),
    state: optional(values.state),
    postal_code: optional(values.postal_code),
    emergency_contact_name: optional(values.emergency_contact_name),
    emergency_contact_phone: optional(values.emergency_contact_phone),
    medical_notes: optional(values.medical_notes),
    default_location:
      values.latitude.trim() && values.longitude.trim()
        ? { latitude: Number(values.latitude), longitude: Number(values.longitude) }
        : null,
  }
}

export default function PatientProfilePage() {
  const { data: profile, error, loading, reload, setData } = useAsyncData(getMyProfile, [])
  const { refreshUser } = useAuth()
  const { setLocation } = usePatientLocation()
  const geo = useGeolocation()
  const [edited, setEdited] = useState<Values | null>(null)
  const [errors, setErrors] = useState<Partial<Record<keyof Values, string>>>({})
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)

  if (loading && !profile) return <LoadingBlock label="Loading your profile…" />
  if (error) return <ErrorBlock error={error} onRetry={reload} />
  if (!profile) return null
  const values = edited ?? fromProfile(profile)

  function set(field: keyof Values, value: string) {
    setEdited((current) => ({ ...(current ?? values), [field]: value }))
    setErrors((current) => ({ ...current, [field]: undefined }))
    setMessage(null)
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const nextErrors = validate(values)
    setErrors(nextErrors)
    if (Object.values(nextErrors).some(Boolean)) return
    setSaving(true)
    try {
      const updated = await updateMyProfile(toPayload(values))
      setData(updated)
      setEdited(null)
      if (updated.default_location) setLocation({ ...updated.default_location, source: 'profile' })
      void refreshUser()
      setMessage({ tone: 'success', text: 'Profile saved.' })
    } catch (caught) {
      const apiError = toApiError(caught)
      setErrors(serverFieldErrors(apiError) as Partial<Record<keyof Values, string>>)
      setMessage({ tone: 'error', text: apiError.message })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="My profile"
        description="Only you can see this profile. Hospitals receive details only from a request you send them."
      />
      <Card className="p-5">
        <p className="font-semibold text-slate-900">Profile {profile.completion.percent}% complete</p>
        {profile.completion.missing.length > 0 && (
          <p className="text-sm text-slate-600">
            Recommended: {profile.completion.missing.map((field) => COMPLETION_LABELS[field] ?? field).join(', ')}.
          </p>
        )}
      </Card>

      <Card className="p-5 sm:p-6">
        <form noValidate onSubmit={handleSubmit} className="space-y-8">
          <fieldset className="grid gap-4 sm:grid-cols-2">
            <legend className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Personal details</legend>
            <TextField label="Full name" value={values.full_name} onChange={(e) => set('full_name', e.target.value)} error={errors.full_name} />
            <TextField label="Phone" type="tel" value={values.phone} onChange={(e) => set('phone', e.target.value)} error={errors.phone} />
            <TextField label="Date of birth" type="date" value={values.date_of_birth} onChange={(e) => set('date_of_birth', e.target.value)} error={errors.date_of_birth} />
            <SelectField label="Gender (optional)" value={values.sex} onChange={(e) => set('sex', e.target.value)}>
              <option value="">Not specified</option>
              {Object.entries(SEX_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </SelectField>
          </fieldset>

          <fieldset className="grid gap-4 sm:grid-cols-2">
            <legend className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Address</legend>
            <TextField label="Address" className="sm:col-span-2" value={values.address_line} onChange={(e) => set('address_line', e.target.value)} />
            <TextField label="City" value={values.city} onChange={(e) => set('city', e.target.value)} />
            <TextField label="State" value={values.state} onChange={(e) => set('state', e.target.value)} />
            <TextField label="Postal code" value={values.postal_code} onChange={(e) => set('postal_code', e.target.value)} error={errors.postal_code} />
          </fieldset>

          <fieldset className="grid gap-4 sm:grid-cols-2">
            <legend className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Emergency contact</legend>
            <TextField label="Contact name" value={values.emergency_contact_name} onChange={(e) => set('emergency_contact_name', e.target.value)} />
            <TextField label="Contact phone" type="tel" value={values.emergency_contact_phone} onChange={(e) => set('emergency_contact_phone', e.target.value)} error={errors.emergency_contact_phone} />
          </fieldset>

          <fieldset className="space-y-4">
            <legend className="mb-2 flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-slate-500">
              <ShieldCheck className="size-4" aria-hidden="true" />
              Medical information (optional)
            </legend>
            <SelectField label="Blood group" value={values.blood_group} onChange={(e) => set('blood_group', e.target.value)} className="max-w-xs">
              <option value="">Not specified</option>
              {BLOOD_GROUPS.map((group) => (
                <option key={group} value={group}>
                  {group}
                </option>
              ))}
            </SelectField>
            <TextAreaField
              label="Allergies, conditions, medication"
              value={values.medical_notes}
              onChange={(e) => set('medical_notes', e.target.value)}
              maxLength={1000}
              hint="Private. Shared with a hospital only if you tick “share medical information” on a request."
            />
          </fieldset>

          <fieldset className="space-y-3">
            <legend className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Default location</legend>
            <p className="text-sm text-slate-600">
              Used to show nearby hospitals. Leave empty if you prefer not to save a location.
            </p>
            <div className="grid gap-4 sm:grid-cols-2">
              <TextField label="Latitude" inputMode="decimal" value={values.latitude} onChange={(e) => set('latitude', e.target.value)} error={errors.latitude} />
              <TextField label="Longitude" inputMode="decimal" value={values.longitude} onChange={(e) => set('longitude', e.target.value)} error={errors.longitude} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="secondary"
                loading={geo.status === 'requesting'}
                loadingText="Locating…"
                onClick={() =>
                  geo.request((position) => {
                    set('latitude', position.latitude.toFixed(6))
                    setEdited((current) => ({ ...(current ?? values), latitude: position.latitude.toFixed(6), longitude: position.longitude.toFixed(6) }))
                  })
                }
              >
                <Crosshair className="size-4" aria-hidden="true" />
                Use my current location
              </Button>
              {(values.latitude || values.longitude) && (
                <Button
                  variant="secondary"
                  onClick={() => setEdited((current) => ({ ...(current ?? values), latitude: '', longitude: '' }))}
                >
                  Remove saved location
                </Button>
              )}
            </div>
            {geo.status === 'denied' && (
              <p role="status" className="text-sm text-amber-800">
                Location permission was denied. You can type coordinates instead.
              </p>
            )}
          </fieldset>

          {message && <Alert tone={message.tone}>{message.text}</Alert>}
          <div className="flex justify-end">
            <Button type="submit" loading={saving} loadingText="Saving…">
              Save profile
            </Button>
          </div>
        </form>
      </Card>
    </div>
  )
}
