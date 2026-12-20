import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { PasswordRequirements } from '../../components/auth/PasswordRequirements'
import { Checkbox } from '../../components/form/Checkbox'
import { PasswordField } from '../../components/form/PasswordField'
import { TextField } from '../../components/form/TextField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { useAuth } from '../../hooks/useAuth'
import { useFieldErrors, type FieldErrors } from '../../hooks/useFieldErrors'
import { toApiError } from '../../services/api'
import { registerPatient } from '../../services/auth.service'
import { focusFirstInvalid, rateLimitMessage, serverFieldErrors } from '../../utils/forms'
import { isStrongPassword, isValidEmail } from '../../utils/validation'

type Field = 'full_name' | 'email' | 'password' | 'confirm' | 'accept_terms'

export default function PatientRegisterPage() {
  const { login } = useAuth()
  const formRef = useRef<HTMLFormElement>(null)

  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [acceptTerms, setAcceptTerms] = useState(false)
  const { errors, setErrors, handleText, handleCheck } = useFieldErrors<Field>()
  const [formError, setFormError] = useState<string | null>(null)
  const [registeredButSignInFailed, setRegisteredButSignInFailed] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  function validate(): FieldErrors<Field> {
    const next: FieldErrors<Field> = {}
    if (fullName.trim().length < 2) next.full_name = 'Enter your full name.'
    if (!email.trim()) next.email = 'Enter your email address.'
    else if (!isValidEmail(email)) next.email = 'Enter a valid email address.'
    if (!isStrongPassword(password)) next.password = 'Choose a password that meets every requirement.'
    if (!confirm) next.confirm = 'Re-enter your password.'
    else if (confirm !== password) next.confirm = 'The passwords do not match.'
    if (!acceptTerms) next.accept_terms = 'You must accept the terms of use to continue.'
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
      await registerPatient({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        accept_terms: acceptTerms,
      })
    } catch (error) {
      const apiError = toApiError(error)
      if (apiError.code === 'email_already_registered') {
        setErrors({ email: 'An account with this email already exists. Sign in instead.' })
        focusFirstInvalid(formRef.current)
      } else if (apiError.code === 'validation_error') {
        setErrors(serverFieldErrors(apiError))
        focusFirstInvalid(formRef.current)
      } else if (apiError.code === 'too_many_requests') {
        setFormError(rateLimitMessage(apiError, 'registration'))
      } else {
        setFormError(apiError.message)
      }
      setSubmitting(false)
      return
    }

    try {
      await login(email.trim(), password, false) // GuestOnlyRoute then opens the patient portal
    } catch {
      setRegisteredButSignInFailed(true)
      setSubmitting(false)
    }
  }

  if (registeredButSignInFailed) {
    return (
      <Alert tone="success" title="Your account has been created">
        We could not sign you in automatically.{' '}
        <Link to="/login" className="font-semibold underline">
          Sign in
        </Link>{' '}
        with your new password.
      </Alert>
    )
  }

  return (
    <div>
      <h1 className="text-2xl font-bold tracking-tight text-slate-900">Create a patient account</h1>
      <p className="mt-2 text-sm text-slate-600">
        For patients and family members. Hospital and ambulance staff are onboarded separately.
      </p>

      <form ref={formRef} noValidate onSubmit={handleSubmit} className="mt-6 space-y-5">
        {formError && <Alert tone="error">{formError}</Alert>}

        <TextField
          label="Full name"
          name="full_name"
          autoComplete="name"
          value={fullName}
          onChange={handleText('full_name', setFullName)}
          error={errors.full_name}
        />
        <TextField
          label="Email address"
          type="email"
          name="email"
          autoComplete="email"
          value={email}
          onChange={handleText('email', setEmail)}
          error={errors.email}
        />
        <PasswordField
          label="Password"
          name="password"
          autoComplete="new-password"
          value={password}
          onChange={handleText('password', setPassword)}
          error={errors.password}
          hint={<PasswordRequirements password={password} />}
        />
        <PasswordField
          label="Confirm password"
          name="confirm_password"
          autoComplete="new-password"
          value={confirm}
          onChange={handleText('confirm', setConfirm)}
          error={errors.confirm}
        />
        <Checkbox
          label="I accept the terms of use. I understand HealthGrid is a development project using synthetic data and is not a medical device."
          checked={acceptTerms}
          onChange={handleCheck('accept_terms', setAcceptTerms)}
          error={errors.accept_terms}
        />

        <Button type="submit" loading={submitting} loadingText="Creating account…" className="w-full">
          Create account
        </Button>
      </form>

      <p className="mt-8 border-t border-slate-200 pt-6 text-sm text-slate-600">
        Already have an account?{' '}
        <Link to="/login" className="font-semibold text-brand-700 hover:text-brand-800">
          Sign in
        </Link>
      </p>
    </div>
  )
}
