import { KeyRound, UserRound } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { PasswordRequirements } from '../../components/auth/PasswordRequirements'
import { PasswordField } from '../../components/form/PasswordField'
import { TextField } from '../../components/form/TextField'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { useAuth } from '../../hooks/useAuth'
import { useFieldErrors, type FieldErrors } from '../../hooks/useFieldErrors'
import { toApiError } from '../../services/api'
import { changePassword } from '../../services/auth.service'
import { updateProfile } from '../../services/users.service'
import { ROLE_LABELS, type CurrentUser } from '../../types/auth'
import { focusFirstInvalid, serverFieldErrors } from '../../utils/forms'
import { isStrongPassword, isValidPhone } from '../../utils/validation'

function ProfileForm({ user }: { user: CurrentUser }) {
  const { refreshUser } = useAuth()
  const formRef = useRef<HTMLFormElement>(null)
  const [fullName, setFullName] = useState(user.full_name)
  const [phone, setPhone] = useState(user.phone ?? '')
  const { errors, setErrors, handleText } = useFieldErrors<'full_name' | 'phone'>()
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const next: FieldErrors<'full_name' | 'phone'> = {}
    if (fullName.trim().length < 2) next.full_name = 'Enter your full name.'
    if (phone.trim() && !isValidPhone(phone)) next.phone = 'Enter a valid phone number.'
    setErrors(next)
    setMessage(null)
    if (Object.keys(next).length > 0) {
      focusFirstInvalid(formRef.current)
      return
    }
    setSaving(true)
    try {
      await updateProfile({ full_name: fullName.trim(), phone: phone.trim() || null })
      await refreshUser()
      setMessage({ tone: 'success', text: 'Profile saved.' })
    } catch (error) {
      const apiError = toApiError(error)
      setErrors(serverFieldErrors(apiError))
      setMessage({ tone: 'error', text: apiError.message })
    } finally {
      setSaving(false)
    }
  }

  return (
    <form ref={formRef} noValidate onSubmit={handleSubmit} className="space-y-5">
      {message && <Alert tone={message.tone}>{message.text}</Alert>}
      <dl className="grid gap-4 rounded-xl bg-slate-50 p-4 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-slate-500">Email (sign-in)</dt>
          <dd className="mt-0.5 font-medium text-slate-900">{user.email}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Account type</dt>
          <dd className="mt-0.5 font-medium text-slate-900">{ROLE_LABELS[user.role]}</dd>
        </div>
      </dl>
      <TextField
        label="Full name"
        name="full_name"
        autoComplete="name"
        value={fullName}
        onChange={handleText('full_name', setFullName)}
        error={errors.full_name}
      />
      <TextField
        label="Phone (optional)"
        type="tel"
        name="phone"
        autoComplete="tel"
        value={phone}
        onChange={handleText('phone', setPhone)}
        error={errors.phone}
      />
      <p className="text-xs text-slate-500">
        Your email, account type and hospital link are managed by HealthGrid and cannot be changed
        here.
      </p>
      <Button type="submit" loading={saving} loadingText="Saving…">
        Save profile
      </Button>
    </form>
  )
}

function ChangePasswordForm() {
  const { clearSession } = useAuth()
  const formRef = useRef<HTMLFormElement>(null)
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const { errors, setErrors, handleText } = useFieldErrors<'current' | 'next' | 'confirm'>()
  const [formError, setFormError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const found: FieldErrors<'current' | 'next' | 'confirm'> = {}
    if (!current) found.current = 'Enter your current password.'
    if (!isStrongPassword(next)) found.next = 'Choose a password that meets every requirement.'
    else if (next === current) found.next = 'The new password must differ from the current one.'
    if (!confirm || confirm !== next) found.confirm = 'The passwords do not match.'
    setErrors(found)
    setFormError(null)
    if (Object.keys(found).length > 0) {
      focusFirstInvalid(formRef.current)
      return
    }
    setSaving(true)
    try {
      await changePassword({
        current_password: current,
        new_password: next,
        new_password_confirm: confirm,
      })
      // The server ended every session, including this one. Clearing it here makes
      // the protected route send us to /login, which shows this notice.
      clearSession({
        tone: 'success',
        message: 'Password changed. You have been signed out on every device; please sign in again.',
      })
    } catch (error) {
      const apiError = toApiError(error)
      if (apiError.code === 'invalid_current_password') {
        setErrors({ current: apiError.message })
        focusFirstInvalid(formRef.current)
      } else {
        setFormError(apiError.message)
      }
      setSaving(false)
    }
  }

  return (
    <form ref={formRef} noValidate onSubmit={handleSubmit} className="space-y-5">
      {formError && <Alert tone="error">{formError}</Alert>}
      <PasswordField
        label="Current password"
        name="current_password"
        autoComplete="current-password"
        value={current}
        onChange={handleText('current', setCurrent)}
        error={errors.current}
      />
      <PasswordField
        label="New password"
        name="new_password"
        autoComplete="new-password"
        value={next}
        onChange={handleText('next', setNext)}
        error={errors.next}
        hint={<PasswordRequirements password={next} />}
      />
      <PasswordField
        label="Confirm new password"
        name="confirm_password"
        autoComplete="new-password"
        value={confirm}
        onChange={handleText('confirm', setConfirm)}
        error={errors.confirm}
      />
      <p className="text-xs text-slate-500">
        Changing your password signs you out on every device, including this one.
      </p>
      <Button type="submit" loading={saving} loadingText="Changing…">
        Change password
      </Button>
    </form>
  )
}

export default function AccountPage() {
  const { user } = useAuth()
  if (!user) return null
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Account settings</h1>
        <p className="mt-1 text-sm text-slate-600">Manage your profile and password.</p>
      </div>
      <Card className="p-6 sm:p-8">
        <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-900">
          <UserRound className="size-5 text-brand-700" aria-hidden="true" />
          Profile
        </h2>
        <div className="mt-5">
          <ProfileForm user={user} />
        </div>
      </Card>
      <Card className="p-6 sm:p-8">
        <h2 className="flex items-center gap-2 text-lg font-semibold text-slate-900">
          <KeyRound className="size-5 text-brand-700" aria-hidden="true" />
          Password
        </h2>
        <div className="mt-5">
          <ChangePasswordForm />
        </div>
      </Card>
    </div>
  )
}
