import { Ambulance, MapPinned } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toApiError } from '../../services/api'
import { requestAmbulance } from '../../services/ambulance.service'
import { ASSIGNMENT_STATUS_LABELS, type AssignmentStatus } from '../../types/ambulance'
import type { EmergencyRequestDetail } from '../../types/emergency'
import { formatDateTime } from '../../utils/format'
import { Alert } from '../ui/Alert'
import { Button } from '../ui/Button'
import { Card } from '../ui/Card'
import { ConfirmDialog } from '../ui/ConfirmDialog'

const CLOSED = ['rejected', 'completed', 'cancelled']
const REQUESTABLE = ['pending_hospital_review', 'accepted']

/**
 * Patient side of ambulance coordination: ask the hospital for an ambulance, see
 * whether one is assigned, and open live tracking. Asking never assigns one.
 */
export function PatientAmbulanceCard({ request, onChange }: { request: EmergencyRequestDetail; onChange: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const info = request.ambulance
  const status = info.assignment_status as AssignmentStatus | null
  const active = info.assignment_id !== null && status !== null && !CLOSED.includes(status)
  const canAsk = REQUESTABLE.includes(request.status) && !info.requested_at && !active
  if (!info.requested_at && !info.assignment_id && !canAsk) return null

  return (
    <Card className="space-y-3 p-5">
      <h2 className="flex items-center gap-2 font-semibold text-slate-900">
        <Ambulance className="size-4 text-brand-700" aria-hidden="true" />
        Ambulance
      </h2>
      {active ? (
        <>
          <p className="text-sm">
            <strong>{ASSIGNMENT_STATUS_LABELS[status]}</strong>
          </p>
          <Link
            to={`/patient/ambulance/${info.assignment_id}`}
            className="inline-flex items-center gap-2 rounded-xl bg-brand-700 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-800"
          >
            <MapPinned className="size-4" aria-hidden="true" />
            Track ambulance
          </Link>
        </>
      ) : info.requested_at ? (
        <>
          <p className="text-sm text-slate-700">
            You asked for an ambulance {formatDateTime(info.requested_at)}. The hospital decides whether it can send one;
            this page updates when an ambulance is assigned.
          </p>
          {status && (
            <p className="text-sm text-slate-600">
              Last trip: {ASSIGNMENT_STATUS_LABELS[status]}
              {info.assignment_id && (
                <>
                  {' · '}
                  <Link className="text-brand-700 underline" to={`/patient/ambulance/${info.assignment_id}`}>
                    details
                  </Link>
                </>
              )}
            </p>
          )}
        </>
      ) : (
        <>
          <p className="text-sm text-slate-700">
            You can ask the hospital to send an ambulance. It is not guaranteed: the hospital decides based on its
            available crews.
          </p>
          <Button onClick={() => setConfirming(true)}>Ask for an ambulance</Button>
        </>
      )}
      <p className="text-xs text-slate-500">
        In a life-threatening emergency, call your local emergency number. Do not wait for HealthGrid.
      </p>
      {error && <Alert tone="error">{error}</Alert>}
      {confirming && (
        <ConfirmDialog
          title="Ask the hospital for an ambulance?"
          confirmLabel="Ask for an ambulance"
          busy={busy}
          error={error}
          onCancel={() => setConfirming(false)}
          onConfirm={async () => {
            setBusy(true)
            setError(null)
            try {
              await requestAmbulance(request.id)
              setConfirming(false)
              onChange()
            } catch (caught) {
              setError(toApiError(caught).message)
            } finally {
              setBusy(false)
            }
          }}
        >
          The hospital sees your request and your pickup location. An ambulance crew is assigned only if the hospital
          dispatches one.
        </ConfirmDialog>
      )}
    </Card>
  )
}
