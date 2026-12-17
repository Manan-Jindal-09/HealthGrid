import { useState, type FormEvent, type ReactNode } from 'react'
import { TextAreaField } from '../form/TextAreaField'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Modal } from '../ui/Modal'

interface ReasonDialogProps {
  title: string
  children?: ReactNode
  label: string
  confirmLabel: string
  /** Minimum length; 0 makes the text optional. */
  minLength?: number
  tone?: 'primary' | 'danger'
  onSubmit: (text: string) => Promise<void>
  onCancel: () => void
}

/** Confirmation that also asks for a reason or a note (stored in the audit trail). */
export function ReasonDialog({
  title,
  children,
  label,
  confirmLabel,
  minLength = 3,
  tone = 'primary',
  onSubmit,
  onCancel,
}: ReasonDialogProps) {
  const [text, setText] = useState('')
  const [fieldError, setFieldError] = useState<string | undefined>()
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (text.trim().length < minLength) {
      setFieldError(`Enter at least ${minLength} characters.`)
      return
    }
    setBusy(true)
    setError(null)
    try {
      await onSubmit(text.trim())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The action failed.')
      setBusy(false)
    }
  }

  return (
    <Modal title={title} onClose={onCancel}>
      <form noValidate onSubmit={handleSubmit} className="space-y-4">
        {children && <div className="text-sm text-slate-700">{children}</div>}
        {error && <Alert tone="error">{error}</Alert>}
        <TextAreaField
          label={label}
          value={text}
          onChange={(event) => {
            setText(event.target.value)
            setFieldError(undefined)
          }}
          error={fieldError}
          rows={3}
          maxLength={2000}
        />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button type="submit" variant={tone} loading={busy} loadingText="Working…">
            {confirmLabel}
          </Button>
        </div>
      </form>
    </Modal>
  )
}
