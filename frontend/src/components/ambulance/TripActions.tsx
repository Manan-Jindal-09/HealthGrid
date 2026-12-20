import { useState } from 'react'
import { toApiError } from '../../services/api'
import { assignmentAction } from '../../services/ambulance.service'
import { ACTION_LABELS, type AssignmentAction, type AssignmentDetail } from '../../types/ambulance'
import { ReasonDialog } from '../hospital/ReasonDialog'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'

const NEEDS_REASON: AssignmentAction[] = ['reject', 'cancel']
const DANGER: AssignmentAction[] = ['reject', 'cancel']
const HELP: Partial<Record<AssignmentAction, string>> = {
  reject: 'The hospital is told and can dispatch another ambulance. Your reason is shown to the hospital.',
  cancel: 'The crew and the patient are told the ambulance is no longer coming. The reason is shown to them.',
}

/**
 * Buttons for exactly the actions the server allows this viewer now
 * (``allowed_actions``). The server re-checks every action.
 */
export function TripActions({
  detail,
  onChange,
}: {
  detail: AssignmentDetail
  onChange: (detail: AssignmentDetail) => void
}) {
  const [busy, setBusy] = useState<AssignmentAction | null>(null)
  const [asking, setAsking] = useState<AssignmentAction | null>(null)
  const [error, setError] = useState<string | null>(null)
  if (detail.allowed_actions.length === 0) return null

  const run = async (action: AssignmentAction, reason?: string) => {
    setBusy(action)
    setError(null)
    try {
      onChange(await assignmentAction(detail.id, action, reason))
    } catch (caught) {
      setError(toApiError(caught).message)
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-3">
      {error && <Alert tone="error">{error}</Alert>}
      <div className="flex flex-wrap gap-2">
        {detail.allowed_actions.map((action) => (
          <Button
            key={action}
            variant={DANGER.includes(action) ? 'danger' : 'primary'}
            loading={busy === action}
            disabled={busy !== null}
            onClick={() => (NEEDS_REASON.includes(action) ? setAsking(action) : void run(action))}
            className="min-h-11"
          >
            {ACTION_LABELS[action]}
          </Button>
        ))}
      </div>
      {asking && (
        <ReasonDialog
          title={`${ACTION_LABELS[asking]}?`}
          label="Reason (required)"
          confirmLabel={ACTION_LABELS[asking]}
          minLength={3}
          tone="danger"
          onCancel={() => setAsking(null)}
          onSubmit={async (text) => {
            try {
              onChange(await assignmentAction(detail.id, asking, text))
            } catch (caught) {
              throw toApiError(caught)
            }
            setAsking(null)
          }}
        >
          {HELP[asking]}
        </ReasonDialog>
      )}
    </div>
  )
}
