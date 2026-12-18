import { LocateFixed, LocateOff, Satellite } from 'lucide-react'
import { useLocationSharing } from '../../hooks/useLocationSharing'
import { formatDateTime } from '../../utils/format'
import { Alert } from '../ui/Alert'
import { Badge } from '../ui/Badge'
import { Button } from '../ui/Button'
import { Card } from '../ui/Card'

const REASONS = {
  stale: 'The last position was too old and was not used.',
  out_of_order: 'A newer position was already received; this one was ignored.',
  inaccurate: 'The last position was too inaccurate and was not used.',
}

/** Operator control: GPS is read only after "Start sharing", for this trip only. */
export function LocationSharingCard({ assignmentId, allowed }: { assignmentId: string; allowed: boolean }) {
  const sharing = useLocationSharing(assignmentId, allowed)
  const active = sharing.status === 'sharing' || sharing.status === 'requesting'
  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold text-slate-900">
          <Satellite className="size-4 text-brand-700" aria-hidden="true" />
          Location sharing
        </h2>
        {sharing.status === 'sharing' ? (
          <Badge tone="success" icon={LocateFixed} label="Sharing your location" context="Location sharing" />
        ) : sharing.status === 'requesting' ? (
          <Badge tone="info" icon={LocateFixed} label="Waiting for GPS…" context="Location sharing" />
        ) : (
          <Badge tone="neutral" icon={LocateOff} label="Not sharing" context="Location sharing" />
        )}
      </div>
      {!allowed ? (
        <p className="text-sm text-slate-600">
          Location sharing is available only on an accepted, active assignment. It stops automatically when the trip
          ends.
        </p>
      ) : (
        <>
          <p className="text-sm text-slate-600">
            While sharing, this device sends its position every few seconds to the patient and the destination hospital
            of this trip only. Keep this page open; sharing stops when you leave the page, press Stop or the trip ends.
          </p>
          <div className="flex flex-wrap gap-2">
            {active ? (
              <Button variant="secondary" onClick={sharing.stop} className="min-h-11">
                <LocateOff className="size-4" aria-hidden="true" />
                Stop sharing
              </Button>
            ) : (
              <Button onClick={sharing.start} className="min-h-11">
                <LocateFixed className="size-4" aria-hidden="true" />
                Start sharing location
              </Button>
            )}
          </div>
          <dl className="grid grid-cols-2 gap-2 text-xs text-slate-600">
            <div>
              <dt>Last position sent</dt>
              <dd className="font-medium text-slate-900">
                {sharing.lastSentAt ? formatDateTime(sharing.lastSentAt) : 'None yet'}
              </dd>
            </div>
            <div>
              <dt>Accuracy</dt>
              <dd className="font-medium text-slate-900">
                {sharing.lastAccuracy !== null ? `about ${Math.round(sharing.lastAccuracy)} m` : '—'}
              </dd>
            </div>
          </dl>
          {sharing.lastResult && !sharing.lastResult.accepted && sharing.lastResult.reason && (
            <Alert tone="warning">{REASONS[sharing.lastResult.reason]}</Alert>
          )}
        </>
      )}
      {sharing.error && <Alert tone="error">{sharing.error}</Alert>}
    </Card>
  )
}
