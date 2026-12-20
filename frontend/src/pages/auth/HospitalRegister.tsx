import { ArrowLeft } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { PasswordRequirements } from '../../components/auth/PasswordRequirements'
import { Checkbox } from '../../components/form/Checkbox'
import { PasswordField } from '../../components/form/PasswordField'
import { TextField } from '../../components/form/TextField'
import { HospitalDetailsFields } from '../../components/hospital/HospitalDetailsFields'
import {
  EMPTY_HOSPITAL_FORM,
  hospitalPayload,
  validateHospitalForm,
  type HospitalField,
  type HospitalFormValues,
} from '../../components/hospital/hospitalForm'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { useAuth } from '../../hooks/useAuth'
import { toApiError, type ApiError } from '../../services/api'
import { registerHospital } from '../../services/hospitals.service'
import { focusFirstInvalid, rateLimitMessage } from '../../utils/forms'
import { isStrongPassword, isValidEmail, isValidPhone } from '../../utils/validation'

type AdminField =
  | 'admin_full_name'
  | 'admin_email'
  | 'admin_phone'
  | 'password'
  | 'confirm'
  | 'accept_terms'
  | 'authorized'
type Errors = Partial<Record<HospitalField | AdminField, string>>

/** Maps "body.hospital.email" / "body.admin.email" from a 422 to form fields. */
function fieldErrorsFrom(error: ApiError): Errors {
  if (error.code !== 'validation_error' || !Array.isArray(error.details)) return {}
  const result: Errors = {}
  for (const item of error.details as { field?: string; message?: string }[]) {
    const parts = item.field?.split('.') ?? []
    const [section, name] = [parts[1], parts[2]]
    let key: string | undefined
    if (section === 'hospital') key = name
    else if (section === 'admin')
      key = name === 'password' ? 'password' : name === 'password_confirm' ? 'confirm' : `admin_${name ?? ''}`
    else if (section === 'accept_terms') key = 'accept_terms'
    else if (section === 'authorized_representative') key = 'authorized'
    if (key && item.message && !(key in result)) result[key as keyof Errors] = item.message
  }
  return result
}

/**
 * Hospital onboarding: creates a NEW hospital (pending verification) and its
 * first administrator in one step. Nothing becomes public until HealthGrid
 * verification staff approve the registration.
 */
export default function HospitalRegisterPage() {
  const { login } = useAuth()
  const formRef = useRef<HTMLFormElement>(null)
  const [values, setValues] = useState<HospitalFormValues>(EMPTY_HOSPITAL_FORM)
  const [adminName, setAdminName] = useState('')
  const [adminEmail, setAdminEmail] = useState('')
  const [adminPhone, setAdminPhone] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [acceptTerms, setAcceptTerms] = useState(false)
  const [authorized, setAuthorized] = useState(false)
  const [errors, setErrors] = useState<Errors>({})
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [registered, setRegistered] = useState(false)

  function clear(field: keyof Errors) {
    setErrors((current) => {
      if (!(field in current)) return current
      const next = { ...current }
      delete next[field]
      return next
    })
  }

  function setHospitalField<F extends HospitalField>(field: F, value: HospitalFormValues[F]) {
    setValues((current) => ({ ...current, [field]: value }))
    clear(field)
  }

  function validate(): Errors {
    const next: Errors = { ...validateHospitalForm(values) }
    if (adminName.trim().length < 2) next.admin_full_name = 'Enter the administrator’s full name.'
    if (!isValidEmail(adminEmail)) next.admin_email = 'Enter a valid email address.'
    if (adminPhone.trim() && !isValidPhone(adminPhone)) next.admin_phone = 'Enter a valid phone number.'
    if (!isStrongPassword(password)) next.password = 'Choose a password that meets every requirement.'
    if (confirm !== password || !confirm) next.confirm = 'The passwords do not match.'
    if (!acceptTerms) next.accept_terms = 'You must accept the terms of use.'
    if (!authorized) next.authorized = 'Confirm that you are authorized to register this hospital.'
    return next
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const nextErrors = validate()
    setErrors(nextErrors)
    setFormError(null)
    if (Object.keys(nextErrors).length > 0) {
      focusFirstInvalid(formRef.current)
      return
    }
    setSubmitting(true)
    try {
      await registerHospital({
        hospital: hospitalPayload(values),
        admin: {
          full_name: adminName.trim(),
          email: adminEmail.trim(),
          phone: adminPhone.trim() || null,
          password,
          password_confirm: confirm,
        },
        accept_terms: acceptTerms,
        authorized_representative: authorized,
      })
    } catch (error) {
      const apiError = toApiError(error)
      if (apiError.code === 'registration_number_taken') {
        setErrors({ registration_number: apiError.message })
        focusFirstInvalid(formRef.current)
      } else if (apiError.code === 'email_already_registered') {
        setErrors({ admin_email: apiError.message })
        focusFirstInvalid(formRef.current)
      } else if (apiError.code === 'validation_error') {
        setErrors(fieldErrorsFrom(apiError))
        setFormError('Some details were not accepted. Check the highlighted fields.')
        focusFirstInvalid(formRef.current)
      } else if (apiError.code === 'too_many_requests') {
        setFormError(rateLimitMessage(apiError, 'registration'))
      } else {
        setFormError(apiError.message)
      }
      setSubmitting(false)
      return
    }
    setRegistered(true)
    try {
      await login(adminEmail.trim(), password, false) // then the hospital dashboard opens
    } catch {
      setSubmitting(false)
    }
  }

  if (registered && !submitting) {
    return (
      <Alert tone="success" title="Hospital registered: pending verification">
        Your registration was submitted. HealthGrid verification staff will review it before the
        hospital becomes visible to patients.{' '}
        <Link to="/login" className="font-semibold underline">
          Sign in
        </Link>{' '}
        to follow its status.
      </Alert>
    )
  }

  return (
    <div>
      <Link
        to="/login"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to sign in
      </Link>
      <h1 className="mt-4 text-2xl font-bold tracking-tight text-slate-900">Register your hospital</h1>
      <p className="mt-2 text-sm text-slate-600">
        This creates a new hospital record and its first administrator account. The hospital stays{' '}
        <strong>pending verification</strong> until HealthGrid staff approve it; nothing is public
        before that. A registration can never take over an existing hospital.
      </p>

      <form ref={formRef} noValidate onSubmit={handleSubmit} className="mt-6 space-y-8">
        {formError && <Alert tone="error">{formError}</Alert>}

        <HospitalDetailsFields values={values} errors={errors} onChange={setHospitalField} />

        <fieldset className="space-y-4">
          <legend className="text-sm font-semibold uppercase tracking-wide text-slate-500">
            Hospital administrator
          </legend>
          <p className="text-sm text-slate-600">
            The person who will manage this hospital on HealthGrid. Use a separate (work) email: an
            email that already has a HealthGrid account cannot be reused.
          </p>
          <TextField
            label="Full name"
            autoComplete="name"
            value={adminName}
            onChange={(event) => {
              setAdminName(event.target.value)
              clear('admin_full_name')
            }}
            error={errors.admin_full_name}
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField
              label="Work email"
              type="email"
              autoComplete="email"
              value={adminEmail}
              onChange={(event) => {
                setAdminEmail(event.target.value)
                clear('admin_email')
              }}
              error={errors.admin_email}
            />
            <TextField
              label="Phone (optional)"
              type="tel"
              value={adminPhone}
              onChange={(event) => {
                setAdminPhone(event.target.value)
                clear('admin_phone')
              }}
              error={errors.admin_phone}
            />
          </div>
          <PasswordField
            label="Password"
            autoComplete="new-password"
            value={password}
            onChange={(event) => {
              setPassword(event.target.value)
              clear('password')
            }}
            error={errors.password}
            hint={<PasswordRequirements password={password} />}
          />
          <PasswordField
            label="Confirm password"
            autoComplete="new-password"
            value={confirm}
            onChange={(event) => {
              setConfirm(event.target.value)
              clear('confirm')
            }}
            error={errors.confirm}
          />
          <Checkbox
            label="I am authorized by this hospital to register it and manage its information on HealthGrid."
            checked={authorized}
            onChange={(event) => {
              setAuthorized(event.target.checked)
              clear('authorized')
            }}
            error={errors.authorized}
          />
          <Checkbox
            label="I accept the terms of use. I understand HealthGrid is a development project using synthetic data and is not a medical device."
            checked={acceptTerms}
            onChange={(event) => {
              setAcceptTerms(event.target.checked)
              clear('accept_terms')
            }}
            error={errors.accept_terms}
          />
        </fieldset>

        <Button type="submit" loading={submitting} loadingText="Submitting registration…" className="w-full">
          Submit for verification
        </Button>
      </form>
    </div>
  )
}
