import { ArrowLeft, ArrowRight, Crosshair, Send } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { Checkbox } from '../../components/form/Checkbox'
import { TextAreaField } from '../../components/form/TextAreaField'
import { TextField } from '../../components/form/TextField'
import { EmergencyNotice } from '../../components/patient/EmergencyNotice'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { approximate, usePatientLocation } from '../../context/patient-location'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useGeolocation } from '../../hooks/useGeolocation'
import { toApiError } from '../../services/api'
import { searchHospitals } from '../../services/discovery.service'
import { createEmergencyRequest } from '../../services/emergency.service'
import { getMyProfile } from '../../services/patients.service'
import {
  PRIORITY_LABELS,
  REQUEST_TYPE_LABELS,
  type EmergencyPriority,
  type EmergencyRequestType,
} from '../../types/emergency'
import { CATEGORY_LABELS, type ResourceCategory } from '../../types/resource'
import { isValidPhone } from '../../utils/validation'

/** Ignore a submit click this soon after the review step appeared (double clicks). */
const REVIEW_GUARD_MS = 800

const STEPS = ['Request type', 'Urgency', 'Details', 'Location', 'Hospital', 'Contact', 'Review'] as const

const PRIORITY_HELP: Record<EmergencyPriority, string> = {
  critical: 'Life may be at risk right now. Call emergency services first.',
  high: 'Needs care within hours.',
  medium: 'Needs care today.',
  low: 'Can wait, but needs attention.',
}

function newKey(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`
}

function Choice({
  name,
  value,
  checked,
  onChange,
  label,
  help,
}: {
  name: string
  value: string
  checked: boolean
  onChange: (value: string) => void
  label: string
  help?: string
}) {
  return (
    <label
      className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 text-sm ${
        checked ? 'border-brand-600 bg-brand-50' : 'border-slate-200 bg-white hover:bg-slate-50'
      }`}
    >
      <input
        type="radio"
        name={name}
        value={value}
        checked={checked}
        onChange={() => onChange(value)}
        className="mt-0.5 accent-brand-700"
      />
      <span>
        <span className="font-medium text-slate-900">{label}</span>
        {help && <span className="block text-slate-600">{help}</span>}
      </span>
    </label>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-[11rem_1fr]">
      <dt className="text-slate-500">{label}</dt>
      <dd className="text-slate-900">{children}</dd>
    </div>
  )
}

/**
 * Guided, mobile-first form in seven steps. Not a triage tool: the patient picks a
 * request category and their own urgency. Nothing is sent until "Submit request".
 */
export default function EmergencyRequestNewPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { location: sessionLocation } = usePatientLocation()
  const profile = useAsyncData(getMyProfile, [])
  const geo = useGeolocation()
  const headingRef = useRef<HTMLHeadingElement>(null)
  const idempotencyKey = useRef(newKey()) // one key per submission: retries reuse it
  // When the review step opened: a double click on "Next" must not also submit.
  const reviewOpenedAt = useRef(0)

  const [step, setStep] = useState(0)
  const [requestType, setRequestType] = useState<EmergencyRequestType | ''>('')
  const [priority, setPriority] = useState<EmergencyPriority | ''>('')
  const [description, setDescription] = useState('')
  const [symptoms, setSymptoms] = useState('')
  const [additional, setAdditional] = useState('')
  const [resources, setResources] = useState<ResourceCategory[]>([])
  const [shareMedical, setShareMedical] = useState(false)
  const [lat, setLat] = useState(sessionLocation ? String(sessionLocation.latitude) : '')
  const [lng, setLng] = useState(sessionLocation ? String(sessionLocation.longitude) : '')
  const [address, setAddress] = useState('')
  const [locationConfirmed, setLocationConfirmed] = useState(false)
  const [hospitalId, setHospitalId] = useState<string>(params.get('hospital') ?? '')
  const [hospitalQuery, setHospitalQuery] = useState('')
  const [phone, setPhone] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const contactPhone = phone ?? profile.data?.phone ?? ''
  const hasLocation = lat.trim() !== '' && lng.trim() !== ''
  const point = hasLocation && !Number.isNaN(Number(lat)) && !Number.isNaN(Number(lng))
    ? approximate({ latitude: Number(lat), longitude: Number(lng) })
    : null
  const hospitals = useAsyncData(
    () => searchHospitals({ q: hospitalQuery.trim() || undefined, lat: point?.lat, lng: point?.lng, page_size: 8 }),
    [hospitalQuery, point?.lat, point?.lng],
  )
  const selectedHospital =
    hospitals.data?.items.find((h) => h.id === hospitalId) ?? null

  function validateStep(index: number): string | null {
    switch (STEPS[index]) {
      case 'Request type':
        return requestType ? null : 'Choose the kind of help you need.'
      case 'Urgency':
        return priority ? null : 'Choose how urgent it feels to you.'
      case 'Location': {
        const latitude = Number(lat)
        const longitude = Number(lng)
        if (!hasLocation || Number.isNaN(latitude) || Number.isNaN(longitude) || Math.abs(latitude) > 90 || Math.abs(longitude) > 180)
          return 'Enter a valid location (latitude -90 to 90, longitude -180 to 180).'
        return locationConfirmed ? null : 'Confirm that this location is correct.'
      }
      case 'Contact':
        return isValidPhone(contactPhone) ? null : 'Enter a phone number the hospital can call.'
      default:
        return null
    }
  }

  function go(next: number) {
    if (next > step) {
      const problem = validateStep(step)
      if (problem) {
        setError(problem)
        return
      }
    }
    setError(null)
    if (STEPS[next] === 'Review') reviewOpenedAt.current = Date.now()
    setStep(next)
    requestAnimationFrame(() => headingRef.current?.focus())
  }

  async function submit() {
    if (Date.now() - reviewOpenedAt.current < REVIEW_GUARD_MS) return
    for (let index = 0; index < STEPS.length - 1; index += 1) {
      const problem = validateStep(index)
      if (problem) {
        setError(`${STEPS[index]}: ${problem}`)
        setStep(index)
        return
      }
    }
    setSubmitting(true)
    setError(null)
    try {
      const created = await createEmergencyRequest(
        {
          request_type: requestType as EmergencyRequestType,
          priority: priority as EmergencyPriority,
          description: description.trim() || null,
          symptoms_summary: symptoms.trim() || null,
          additional_info: additional.trim() || null,
          required_resources: resources,
          location: { latitude: Number(lat), longitude: Number(lng) },
          location_address: address.trim() || null,
          contact_phone: contactPhone.trim(),
          hospital_id: hospitalId || null,
          share_medical_info: shareMedical,
        },
        idempotencyKey.current,
      )
      navigate(`/patient/requests/${created.id}`, { state: { justCreated: true } })
    } catch (caught) {
      setError(toApiError(caught).message)
      setSubmitting(false)
    }
  }

  const stepName = STEPS[step]
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">New emergency request</h1>
        <p className="mt-1 text-sm text-slate-600">
          Ask a hospital on HealthGrid for help. A submitted request is <strong>not</strong> an acceptance: the
          hospital reviews it first.
        </p>
      </div>
      <EmergencyNotice />

      <nav aria-label="Form progress">
        <ol className="flex flex-wrap gap-1.5 text-xs">
          {STEPS.map((name, index) => (
            <li
              key={name}
              aria-current={index === step ? 'step' : undefined}
              className={`rounded-full px-2.5 py-1 font-medium ${
                index === step
                  ? 'bg-brand-700 text-white'
                  : index < step
                    ? 'bg-brand-50 text-brand-800'
                    : 'bg-slate-100 text-slate-500'
              }`}
            >
              {index + 1}. {name}
            </li>
          ))}
        </ol>
      </nav>

      <Card className="p-5 sm:p-6">
        <h2 ref={headingRef} tabIndex={-1} className="text-lg font-semibold text-slate-900 focus:outline-none">
          Step {step + 1} of {STEPS.length}: {stepName}
        </h2>
        {error && (
          <Alert tone="error" className="mt-3">
            {error}
          </Alert>
        )}

        <div className="mt-4 space-y-3">
          {stepName === 'Request type' && (
            <fieldset className="grid gap-2 sm:grid-cols-2">
              <legend className="sr-only">Request type</legend>
              {Object.entries(REQUEST_TYPE_LABELS).map(([value, label]) => (
                <Choice key={value} name="request_type" value={value} label={label} checked={requestType === value} onChange={(v) => setRequestType(v as EmergencyRequestType)} />
              ))}
            </fieldset>
          )}

          {stepName === 'Urgency' && (
            <fieldset className="space-y-2">
              <legend className="mb-2 text-sm text-slate-600">
                How urgent does it feel to you? This is <strong>self-reported</strong>; it is not a medical triage
                and does not replace a clinician’s assessment.
              </legend>
              {(Object.keys(PRIORITY_LABELS) as EmergencyPriority[]).map((value) => (
                <Choice key={value} name="priority" value={value} label={PRIORITY_LABELS[value]} help={PRIORITY_HELP[value]} checked={priority === value} onChange={(v) => setPriority(v as EmergencyPriority)} />
              ))}
            </fieldset>
          )}

          {stepName === 'Details' && (
            <>
              <p className="text-sm text-slate-600">All optional. Share only what helps the hospital prepare.</p>
              <TextAreaField label="Brief description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={1000} rows={2} />
              <TextAreaField label="Symptoms (optional)" value={symptoms} onChange={(e) => setSymptoms(e.target.value)} maxLength={1000} rows={2} />
              <TextAreaField label="Anything else (optional)" value={additional} onChange={(e) => setAdditional(e.target.value)} maxLength={1000} rows={2} />
              <fieldset>
                <legend className="text-sm font-medium text-slate-800">Resources you think are needed (optional)</legend>
                <div className="mt-2 grid gap-2 sm:grid-cols-2">
                  {(Object.keys(CATEGORY_LABELS) as ResourceCategory[]).map((category) => (
                    <Checkbox
                      key={category}
                      label={CATEGORY_LABELS[category]}
                      checked={resources.includes(category)}
                      onChange={(e) =>
                        setResources((current) =>
                          e.target.checked ? [...current, category] : current.filter((c) => c !== category),
                        )
                      }
                    />
                  ))}
                </div>
              </fieldset>
              <Checkbox
                label="Share my age, gender, blood group and medical notes from my profile with the selected hospital."
                checked={shareMedical}
                onChange={(e) => setShareMedical(e.target.checked)}
              />
            </>
          )}

          {stepName === 'Location' && (
            <>
              <p className="text-sm text-slate-600">
                Where should help come to? Your exact location is shared only with the hospital you choose.
              </p>
              <Button
                variant="secondary"
                loading={geo.status === 'requesting'}
                loadingText="Locating…"
                onClick={() =>
                  geo.request((position) => {
                    setLat(position.latitude.toFixed(6))
                    setLng(position.longitude.toFixed(6))
                    setLocationConfirmed(false)
                  })
                }
              >
                <Crosshair className="size-4" aria-hidden="true" />
                Use my current location
              </Button>
              {geo.status === 'denied' && (
                <p role="status" className="text-sm text-amber-800">Location permission was denied. Enter it below instead.</p>
              )}
              <div className="grid gap-3 sm:grid-cols-2">
                <TextField label="Latitude" inputMode="decimal" value={lat} onChange={(e) => { setLat(e.target.value); setLocationConfirmed(false) }} />
                <TextField label="Longitude" inputMode="decimal" value={lng} onChange={(e) => { setLng(e.target.value); setLocationConfirmed(false) }} />
              </div>
              <TextField label="Address or landmark (optional)" value={address} onChange={(e) => setAddress(e.target.value)} maxLength={255} />
              <Checkbox label="I confirm this location is correct." checked={locationConfirmed} onChange={(e) => setLocationConfirmed(e.target.checked)} />
            </>
          )}

          {stepName === 'Hospital' && (
            <>
              <p className="text-sm text-slate-600">
                Choose an approved hospital, or decide later. HealthGrid does not choose a hospital for you.
              </p>
              <TextField label="Search hospitals" type="search" value={hospitalQuery} onChange={(e) => setHospitalQuery(e.target.value)} />
              <fieldset className="space-y-2">
                <legend className="sr-only">Hospital</legend>
                <Choice name="hospital" value="" label="Decide later" help="No hospital sees the request until you choose one." checked={hospitalId === ''} onChange={() => setHospitalId('')} />
                {hospitals.error && <Alert tone="error">{hospitals.error.message}</Alert>}
                {(hospitals.data?.items ?? []).map((hospital) => (
                  <Choice
                    key={hospital.id}
                    name="hospital"
                    value={hospital.id}
                    label={hospital.name}
                    help={`${hospital.city}${hospital.distance_km !== null ? ` · ${hospital.distance_km} km` : ''}${hospital.emergency_services_available ? ' · emergency services' : ''}`}
                    checked={hospitalId === hospital.id}
                    onChange={setHospitalId}
                  />
                ))}
              </fieldset>
            </>
          )}

          {stepName === 'Contact' && (
            <TextField
              label="Phone number for this request"
              type="tel"
              value={contactPhone}
              onChange={(e) => setPhone(e.target.value)}
              hint="The selected hospital uses this number to reach you."
            />
          )}

          {stepName === 'Review' && (
            <dl className="divide-y divide-slate-100 text-sm">
              <Row label="Request type">{requestType ? REQUEST_TYPE_LABELS[requestType] : '—'}</Row>
              <Row label="Urgency (self-reported)">{priority ? PRIORITY_LABELS[priority] : '—'}</Row>
              <Row label="Description">{description.trim() || '—'}</Row>
              <Row label="Symptoms">{symptoms.trim() || '—'}</Row>
              <Row label="Resources">{resources.length ? resources.map((r) => CATEGORY_LABELS[r]).join(', ') : '—'}</Row>
              <Row label="Location">
                {lat}, {lng}
                {address.trim() && ` · ${address.trim()}`}
              </Row>
              <Row label="Hospital">{hospitalId ? (selectedHospital?.name ?? 'Selected hospital') : 'Decide later'}</Row>
              <Row label="Contact phone">{contactPhone}</Row>
              <Row label="Medical details">{shareMedical ? 'Shared with the hospital' : 'Not shared'}</Row>
            </dl>
          )}
        </div>

        <div className="mt-6 flex flex-wrap justify-between gap-2 border-t border-slate-100 pt-4">
          <Button variant="secondary" onClick={() => go(step - 1)} disabled={step === 0 || submitting}>
            <ArrowLeft className="size-4" aria-hidden="true" />
            Back
          </Button>
          {stepName === 'Review' ? (
            <Button key="submit" onClick={submit} loading={submitting} loadingText="Submitting…">
              <Send className="size-4" aria-hidden="true" />
              Submit request
            </Button>
          ) : (
            <Button key="next" onClick={() => go(step + 1)}>
              Next
              <ArrowRight className="size-4" aria-hidden="true" />
            </Button>
          )}
        </div>
      </Card>
    </div>
  )
}
