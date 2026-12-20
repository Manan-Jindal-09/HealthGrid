import { ArrowLeft, Ambulance } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { PasswordRequirements } from '../../components/auth/PasswordRequirements'
import { Checkbox } from '../../components/form/Checkbox'
import { PasswordField } from '../../components/form/PasswordField'
import { TextField } from '../../components/form/TextField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { FullPageLoader } from '../../components/ui/FullPageLoader'
import { useAuth } from '../../hooks/useAuth'
import { useFieldErrors, type FieldErrors } from '../../hooks/useFieldErrors'
import { toApiError } from '../../services/api'
import { registerOperator, verifyInvitation } from '../../services/auth.service'
import type { InvitationDetails } from '../../types/auth'
import { focusFirstInvalid, serverFieldErrors } from '../../utils/forms'
import { isStrongPassword, isValidPhone } from '../../utils/validation'

type InvitationState =
  | { phase: 'missing' }
  | { phase: 'checking' }
  | { phase: 'invalid'; message: string }
  | { phase: 'valid'; details: InvitationDetails }

type Field = 'full_name' | 'phone' | 'password' | 'confirm' | 'accept_terms'

/** Reads "#invite=<token>". A URL fragment is never sent to servers or logged. */
function tokenFromHash(hash: string): string | null {
  return new URLSearchParams(hash.replace(/^#/, '')).get('invite')
}

export default function OperatorRegisterPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const { login } = useAuth()
  const formRef = useRef<HTMLFormElement>(null)

  const [token] = useState(() => tokenFromHash(location.hash))
  const [invitation, setInvitation] = useState<InvitationState>(() =>
    token ? { phase: 'checking' } : { phase: 'missing' },
  )
  const [fullName, setFullName] = useState('')
  const [phone, setPhone] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [acceptTerms, setAcceptTerms] = useState(false)
  const { errors, setErrors, handleText, handleCheck } = useFieldErrors<Field>()
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (!token) return
    // Remove the token from the address bar and browser history once it is read.
    if (location.hash) navigate({ pathname: location.pathname, hash: '' }, { replace: true })
    let cancelled = false
    verifyInvitation(token)
      .then((details) => !cancelled && setInvitation({ phase: 'valid', details }))
      .catch((error: unknown) => {
        if (!cancelled) setInvitation({ phase: 'invalid', message: toApiError(error).message })
      })
    return () => {
      cancelled = true
    }
    // Runs once for the token captured on first render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  function validate(): FieldErrors<Field> {
    const next: FieldErrors<Field> = {}
    if (fullName.trim().length < 2) next.full_name = 'Enter your full name.'
    if (phone.trim() && !isValidPhone(phone)) next.phone = 'Enter a valid phone number.'
    if (!isStrongPassword(password)) next.password = 'Choose a password that meets every requirement.'
    if (confirm !== password || !confirm) next.confirm = 'The passwords do not match.'
    if (!acceptTerms) next.accept_terms = 'You must accept the terms of use to continue.'
    return next
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (invitation.phase !== 'valid' || !token) return
    const nextErrors = validate()
    setErrors(nextErrors)
    setFormError(null)
    if (Object.keys(nextErrors).length > 0) {
      focusFirstInvalid(formRef.current)
      return
    }
    setSubmitting(true)
    try {
      await registerOperator({
        invitation_token: token,
        full_name: fullName.trim(),
        phone: phone.trim() || null,
        password,
        accept_terms: acceptTerms,
      })
      await login(invitation.details.email, password, false)
    } catch (error) {
      const apiError = toApiError(error)
      if (apiError.code === 'validation_error') setErrors(serverFieldErrors(apiError))
      else setFormError(apiError.message)
      setSubmitting(false)
    }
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
      <div className="mt-4 flex items-center gap-3">
        <span className="flex size-10 items-center justify-center rounded-xl bg-brand-50 text-brand-700">
          <Ambulance className="size-5" aria-hidden="true" />
        </span>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Ambulance operator sign-up</h1>
      </div>

      {invitation.phase === 'missing' && (
        <Alert tone="info" title="Invitation required" className="mt-6">
          Ambulance operators join HealthGrid by invitation only, so nobody can give themselves
          operator access. Ask your HealthGrid coordinator for an invitation link. Each link works
          once and expires after 72 hours.
        </Alert>
      )}

      {invitation.phase === 'checking' && <FullPageLoader label="Checking your invitation…" />}

      {invitation.phase === 'invalid' && (
        <Alert tone="error" title="This invitation cannot be used" className="mt-6">
          {invitation.message} Ask your coordinator for a new invitation.
        </Alert>
      )}

      {invitation.phase === 'valid' && (
        <form ref={formRef} noValidate onSubmit={handleSubmit} className="mt-6 space-y-5">
          <Alert tone="info">
            Invitation for <strong>{invitation.details.email}</strong>. This email becomes your
            sign-in.
          </Alert>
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
            label="Mobile number (optional)"
            type="tel"
            name="phone"
            autoComplete="tel"
            value={phone}
            onChange={handleText('phone', setPhone)}
            error={errors.phone}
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
            label="I accept the terms of use. I understand HealthGrid is a development project using synthetic data."
            checked={acceptTerms}
            onChange={handleCheck('accept_terms', setAcceptTerms)}
            error={errors.accept_terms}
          />
          <Button type="submit" loading={submitting} loadingText="Creating account…" className="w-full">
            Create operator account
          </Button>
        </form>
      )}
    </div>
  )
}
