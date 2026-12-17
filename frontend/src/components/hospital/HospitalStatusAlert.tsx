import { Link } from 'react-router'
import type { HospitalPrivate } from '../../types/hospital'
import { Alert } from '../ui/Alert'

/** Explains what the hospital's verification status means and what to do next. */
export function HospitalStatusAlert({ hospital }: { hospital: HospitalPrivate }) {
  switch (hospital.verification_status) {
    case 'pending':
      return (
        <Alert tone="info" title="Waiting for verification">
          HealthGrid staff have not reviewed your registration yet. You can already add departments,
          specialists and resources; nothing is shown to patients until the hospital is approved.
        </Alert>
      )
    case 'under_review':
      return (
        <Alert tone="info" title="Under review">
          A verification officer is reviewing your registration. Profile editing is paused until
          the decision.
        </Alert>
      )
    case 'changes_requested':
      return (
        <Alert tone="warning" title="Changes requested">
          {hospital.verification_notes && <p className="whitespace-pre-line">{hospital.verification_notes}</p>}
          <p className="mt-1">
            Update your{' '}
            <Link to="/hospital/profile" className="font-semibold underline">
              hospital profile
            </Link>
            , then{' '}
            <Link to="/hospital/verification" className="font-semibold underline">
              resubmit it
            </Link>
            .
          </p>
        </Alert>
      )
    case 'rejected':
      return (
        <Alert tone="error" title="Registration rejected">
          {hospital.rejection_reason && <p className="whitespace-pre-line">{hospital.rejection_reason}</p>}
          <p className="mt-1">Data can no longer be changed. Contact HealthGrid support if this is a mistake.</p>
        </Alert>
      )
    case 'approved':
      return null
  }
}
