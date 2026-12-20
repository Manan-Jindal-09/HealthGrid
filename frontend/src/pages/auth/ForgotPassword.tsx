import { ArrowLeft } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { TextField } from '../../components/form/TextField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { toApiError } from '../../services/api'
import { requestPasswordReset } from '../../services/auth.service'
import type { PasswordResetRequestResponse } from '../../types/auth'
import { focusFirstInvalid, rateLimitMessage } from '../../utils/forms'
import { isValidEmail } from '../../utils/validation'

export default function ForgotPasswordPage() {
  const formRef = useRef<HTMLFormElement>(null)
  const [email, setEmail] = useState('')
  const [emailError, setEmailError] = useState<string | undefined>()
  const [formError, setFormError] = useState<string | null>(null)
  const [result, setResult] = useState<PasswordResetRequestResponse | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const error = !email.trim()
      ? 'Enter your email address.'
      : !isValidEmail(email)
        ? 'Enter a valid email address.'
        : undefined
    setEmailError(error)
    setFormError(null)
    if (error) {
      focusFirstInvalid(formRef.current)
      return
    }
    setSubmitting(true)
    try {
      setResult(await requestPasswordReset(email.trim()))
    } catch (caught) {
      const apiError = toApiError(caught)
      setFormError(
        apiError.code === 'too_many_requests'
          ? rateLimitMessage(apiError, 'reset')
          : apiError.message,
      )
    } finally {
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
      <h1 className="mt-4 text-2xl font-bold tracking-tight text-slate-900">Reset your password</h1>

      {result ? (
        <div className="mt-6 space-y-4">
          <Alert tone="success">{result.message}</Alert>
          {result.delivery === 'development_response' && (
            <Alert tone="warning" title="Development mode: no email was sent">
              HealthGrid has no email service yet, so in development the reset link is shown here
              instead.{' '}
              {result.dev_reset_token ? (
                <Link
                  to={`/reset-password#token=${result.dev_reset_token}`}
                  className="font-semibold underline"
                >
                  Open the reset link
                </Link>
              ) : (
                'No link was issued: either no active account uses this email, or it was deactivated.'
              )}
            </Alert>
          )}
          {result.delivery === 'not_configured' && (
            <Alert tone="warning" title="Email delivery is not configured">
              This server cannot send reset emails yet. Contact HealthGrid support to regain access.
            </Alert>
          )}
        </div>
      ) : (
        <>
          <p className="mt-2 text-sm text-slate-600">
            Enter the email you use for HealthGrid. Reset links work once and expire after 15
            minutes.
          </p>
          <form ref={formRef} noValidate onSubmit={handleSubmit} className="mt-6 space-y-5">
            {formError && <Alert tone="error">{formError}</Alert>}
            <TextField
              label="Email address"
              type="email"
              name="email"
              autoComplete="email"
              value={email}
              onChange={(event) => {
                setEmail(event.target.value)
                setEmailError(undefined)
              }}
              error={emailError}
            />
            <Button type="submit" loading={submitting} loadingText="Sending…" className="w-full">
              Request reset link
            </Button>
          </form>
        </>
      )}
    </div>
  )
}
