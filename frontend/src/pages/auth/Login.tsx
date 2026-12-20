import { useRef, useState, type FormEvent } from 'react'
import { Link, useLocation } from 'react-router'
import { Checkbox } from '../../components/form/Checkbox'
import { PasswordField } from '../../components/form/PasswordField'
import { TextField } from '../../components/form/TextField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import type { SignOutNotice } from '../../context/auth-context'
import { useAuth } from '../../hooks/useAuth'
import { useFieldErrors, type FieldErrors } from '../../hooks/useFieldErrors'
import { toApiError } from '../../services/api'
import { focusFirstInvalid, rateLimitMessage } from '../../utils/forms'
import { isValidEmail } from '../../utils/validation'

type Field = 'email' | 'password'

export default function LoginPage() {
  const { login } = useAuth()
  const location = useLocation()
  const routeState = location.state as { notice?: SignOutNotice | null; from?: string } | null
  const formRef = useRef<HTMLFormElement>(null)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const { errors, setErrors, handleText } = useFieldErrors<Field>()
  const [formError, setFormError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  function validate(): FieldErrors<Field> {
    const next: FieldErrors<Field> = {}
    if (!email.trim()) next.email = 'Enter your email address.'
    else if (!isValidEmail(email)) next.email = 'Enter a valid email address.'
    if (!password) next.password = 'Enter your password.'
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
      // On success the user is stored in AuthContext and GuestOnlyRoute
      // redirects to the page they wanted or to their role's home page.
      await login(email.trim(), password, rememberMe)
    } catch (error) {
      const apiError = toApiError(error)
      setFormError(
        apiError.code === 'too_many_requests' ? rateLimitMessage(apiError, 'sign-in') : apiError.message,
      )
      setSubmitting(false)
    }
  }

  return (
    <div>
      <h1 className="text-2xl font-bold tracking-tight text-slate-900">Sign in to HealthGrid</h1>
      <p className="mt-2 text-sm text-slate-600">
        Patients, hospital administrators, ambulance operators and verification staff all sign in
        here.
      </p>

      {routeState?.notice && (
        <Alert tone={routeState.notice.tone} className="mt-6">
          {routeState.notice.message}
        </Alert>
      )}
      {routeState?.from && !routeState.notice && (
        <Alert tone="info" className="mt-6">
          Please sign in to continue.
        </Alert>
      )}

      <form ref={formRef} noValidate onSubmit={handleSubmit} className="mt-6 space-y-5">
        {formError && <Alert tone="error">{formError}</Alert>}

        <TextField
          label="Email address"
          type="email"
          name="email"
          autoComplete="email"
          value={email}
          onChange={handleText('email', setEmail)}
          error={errors.email}
        />
        <div>
          <PasswordField
            label="Password"
            name="password"
            autoComplete="current-password"
            value={password}
            onChange={handleText('password', setPassword)}
            error={errors.password}
          />
          <div className="mt-2 text-right">
            <Link
              to="/forgot-password"
              className="text-sm font-medium text-brand-700 hover:text-brand-800"
            >
              Forgot password?
            </Link>
          </div>
        </div>

        <Checkbox
          label={
            <>
              Keep me signed in on this device
              <span className="block text-xs text-slate-500">
                Up to 30 days. Leave unchecked on shared computers: the session then ends when the
                browser closes.
              </span>
            </>
          }
          checked={rememberMe}
          onChange={(event) => setRememberMe(event.target.checked)}
        />

        <Button type="submit" loading={submitting} loadingText="Signing in…" className="w-full">
          Sign in
        </Button>
      </form>

      <div className="mt-8 space-y-3 border-t border-slate-200 pt-6 text-sm text-slate-600">
        <p>
          New patient?{' '}
          <Link to="/register" className="font-semibold text-brand-700 hover:text-brand-800">
            Create an account
          </Link>
        </p>
        <p>
          Hospital?{' '}
          <Link
            to="/register/hospital"
            className="font-semibold text-brand-700 hover:text-brand-800"
          >
            Hospital onboarding
          </Link>
          {' · '}Ambulance crew?{' '}
          <Link
            to="/register/operator"
            className="font-semibold text-brand-700 hover:text-brand-800"
          >
            Use your invitation
          </Link>
        </p>
      </div>
    </div>
  )
}
