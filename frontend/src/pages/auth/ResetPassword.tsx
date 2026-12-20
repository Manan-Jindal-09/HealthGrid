import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { PasswordRequirements } from '../../components/auth/PasswordRequirements'
import { PasswordField } from '../../components/form/PasswordField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { useFieldErrors, type FieldErrors } from '../../hooks/useFieldErrors'
import { toApiError } from '../../services/api'
import { confirmPasswordReset } from '../../services/auth.service'
import { focusFirstInvalid } from '../../utils/forms'
import { isStrongPassword } from '../../utils/validation'

/** Reads "#token=<token>". A URL fragment is never sent to servers or logged. */
function tokenFromHash(hash: string): string | null {
  return new URLSearchParams(hash.replace(/^#/, '')).get('token')
}

export default function ResetPasswordPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const formRef = useRef<HTMLFormElement>(null)
  const [token] = useState(() => tokenFromHash(location.hash))
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const { errors, setErrors, handleText } = useFieldErrors<'password' | 'confirm'>()
  const [formError, setFormError] = useState<string | null>(null)
  const [done, setDone] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  // Remove the token from the address bar and browser history once it is read.
  useEffect(() => {
    if (location.hash) navigate({ pathname: location.pathname, hash: '' }, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!token) return
    const next: FieldErrors<'password' | 'confirm'> = {}
    if (!isStrongPassword(password)) next.password = 'Choose a password that meets every requirement.'
    if (!confirm || confirm !== password) next.confirm = 'The passwords do not match.'
    setErrors(next)
    setFormError(null)
    if (Object.keys(next).length > 0) {
      focusFirstInvalid(formRef.current)
      return
    }
    setSubmitting(true)
    try {
      await confirmPasswordReset(token, password, confirm)
      setDone(true)
    } catch (error) {
      setFormError(toApiError(error).message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div>
      <h1 className="text-2xl font-bold tracking-tight text-slate-900">Choose a new password</h1>

      {!token && (
        <Alert tone="error" title="This reset link is incomplete" className="mt-6">
          Open the full link again, or{' '}
          <Link to="/forgot-password" className="font-semibold underline">
            request a new one
          </Link>
          .
        </Alert>
      )}

      {token && done && (
        <Alert tone="success" title="Your password has been reset" className="mt-6">
          For your security, every device was signed out.{' '}
          <Link to="/login" className="font-semibold underline">
            Sign in with your new password
          </Link>
          .
        </Alert>
      )}

      {token && !done && (
        <form ref={formRef} noValidate onSubmit={handleSubmit} className="mt-6 space-y-5">
          {formError && (
            <Alert tone="error">
              {formError}{' '}
              <Link to="/forgot-password" className="font-semibold underline">
                Request a new link
              </Link>
            </Alert>
          )}
          <PasswordField
            label="New password"
            name="new_password"
            autoComplete="new-password"
            value={password}
            onChange={handleText('password', setPassword)}
            error={errors.password}
            hint={<PasswordRequirements password={password} />}
          />
          <PasswordField
            label="Confirm new password"
            name="confirm_password"
            autoComplete="new-password"
            value={confirm}
            onChange={handleText('confirm', setConfirm)}
            error={errors.confirm}
          />
          <Button type="submit" loading={submitting} loadingText="Saving…" className="w-full">
            Reset password
          </Button>
        </form>
      )}
    </div>
  )
}
