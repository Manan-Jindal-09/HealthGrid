import { LocateFixed } from 'lucide-react'
import { useState, type ChangeEvent, type ReactNode } from 'react'
import { HOSPITAL_TYPE_LABELS, OWNERSHIP_LABELS } from '../../types/hospital'
import { Checkbox } from '../form/Checkbox'
import { SelectField } from '../form/SelectField'
import { TextAreaField } from '../form/TextAreaField'
import { TextField } from '../form/TextField'
import type { HospitalField, HospitalFormValues } from './hospitalForm'

interface HospitalDetailsFieldsProps {
  values: HospitalFormValues
  errors: Partial<Record<HospitalField, string>>
  onChange: <F extends HospitalField>(field: F, value: HospitalFormValues[F]) => void
  /** Registration number cannot change after registration. */
  showRegistrationNumber?: boolean
  /** Name, type and ownership are locked after approval. */
  identityLocked?: boolean
  disabled?: boolean
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-4">
      <legend className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</legend>
      {children}
    </fieldset>
  )
}

/** Hospital details shared by the registration form and the profile editor. */
export function HospitalDetailsFields({
  values,
  errors,
  onChange,
  showRegistrationNumber = true,
  identityLocked = false,
  disabled = false,
}: HospitalDetailsFieldsProps) {
  const [locating, setLocating] = useState(false)
  const [locationError, setLocationError] = useState<string | null>(null)
  const text = (field: HospitalField) => (event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    onChange(field, event.target.value as never)
  const identityHint = identityLocked
    ? 'Locked after approval. Contact HealthGrid support to change it.'
    : undefined

  function fillCurrentLocation() {
    if (!navigator.geolocation) {
      setLocationError('Location is not available in this browser. Enter the coordinates.')
      return
    }
    setLocating(true)
    setLocationError(null)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        onChange('latitude', position.coords.latitude.toFixed(6))
        onChange('longitude', position.coords.longitude.toFixed(6))
        setLocating(false)
      },
      () => {
        setLocationError('Could not read your location. Enter the coordinates instead.')
        setLocating(false)
      },
      { timeout: 10000 },
    )
  }

  return (
    <div className="space-y-8">
      <Section title="Hospital">
        <TextField
          label="Hospital name"
          value={values.name}
          onChange={text('name')}
          error={errors.name}
          hint={identityHint}
          disabled={disabled || identityLocked}
          autoComplete="organization"
        />
        {showRegistrationNumber && (
          <TextField
            label="Registration / licence number"
            value={values.registration_number}
            onChange={text('registration_number')}
            error={errors.registration_number}
            hint="As printed on the official registration. Each number can be registered only once."
            disabled={disabled}
          />
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            label="Hospital type"
            value={values.hospital_type}
            onChange={text('hospital_type')}
            error={errors.hospital_type}
            disabled={disabled || identityLocked}
          >
            <option value="">Choose…</option>
            {Object.entries(HOSPITAL_TYPE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Ownership"
            value={values.ownership_type}
            onChange={text('ownership_type')}
            error={errors.ownership_type}
            disabled={disabled || identityLocked}
          >
            <option value="">Choose…</option>
            {Object.entries(OWNERSHIP_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </SelectField>
        </div>
        <TextAreaField
          label="Description (optional)"
          value={values.description}
          onChange={text('description')}
          maxLength={2000}
          disabled={disabled}
        />
      </Section>

      <Section title="Contact">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            label="Official email"
            type="email"
            value={values.email}
            onChange={text('email')}
            error={errors.email}
            hint="Used for verification. Not shown publicly."
            disabled={disabled}
          />
          <TextField
            label="Main phone"
            type="tel"
            value={values.phone}
            onChange={text('phone')}
            error={errors.phone}
            disabled={disabled}
          />
          <TextField
            label="Emergency phone (optional)"
            type="tel"
            value={values.emergency_phone}
            onChange={text('emergency_phone')}
            error={errors.emergency_phone}
            disabled={disabled}
          />
          <TextField
            label="Website (optional)"
            type="url"
            value={values.website}
            onChange={text('website')}
            error={errors.website}
            placeholder="https://"
            disabled={disabled}
          />
        </div>
      </Section>

      <Section title="Address and location">
        <TextField
          label="Street address"
          value={values.address_line}
          onChange={text('address_line')}
          error={errors.address_line}
          autoComplete="street-address"
          disabled={disabled}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="City" value={values.city} onChange={text('city')} error={errors.city} disabled={disabled} />
          <TextField label="State" value={values.state} onChange={text('state')} error={errors.state} disabled={disabled} />
          <TextField
            label="Postal code"
            value={values.postal_code}
            onChange={text('postal_code')}
            error={errors.postal_code}
            disabled={disabled}
          />
          <TextField label="Country" value={values.country} onChange={text('country')} error={errors.country} disabled={disabled} />
          <TextField
            label="Latitude"
            inputMode="decimal"
            value={values.latitude}
            onChange={text('latitude')}
            error={errors.latitude}
            hint="Decimal degrees, e.g. 18.5308"
            disabled={disabled}
          />
          <TextField
            label="Longitude"
            inputMode="decimal"
            value={values.longitude}
            onChange={text('longitude')}
            error={errors.longitude}
            hint="Decimal degrees, e.g. 73.8475"
            disabled={disabled}
          />
        </div>
        {!disabled && (
          <div className="text-sm">
            <button
              type="button"
              onClick={fillCurrentLocation}
              disabled={locating}
              className="inline-flex items-center gap-1.5 font-medium text-brand-700 hover:text-brand-800"
            >
              <LocateFixed className="size-4" aria-hidden="true" />
              {locating ? 'Reading location…' : 'Use my current location (when at the hospital)'}
            </button>
            {locationError && <p className="mt-1 text-xs text-red-700">{locationError}</p>}
          </div>
        )}
      </Section>

      <Section title="Services and hours">
        <Checkbox
          label="Emergency services available"
          checked={values.emergency_services_available}
          onChange={(event) => onChange('emergency_services_available', event.target.checked)}
          disabled={disabled}
        />
        <Checkbox
          label="Open 24 hours"
          checked={values.open_24_hours}
          onChange={(event) => onChange('open_24_hours', event.target.checked)}
          disabled={disabled}
        />
        <TextField
          label="Operating hours / OPD timings (optional)"
          value={values.operating_hours}
          onChange={text('operating_hours')}
          placeholder="e.g. OPD Mon–Sat 09:00–17:00"
          maxLength={255}
          disabled={disabled}
        />
      </Section>
    </div>
  )
}
