import { ArrowLeft, CircleCheck, CircleX, PencilLine, Search } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { HospitalFacts } from '../../components/hospital/HospitalFacts'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import { ReviewTimeline } from '../../components/hospital/ReviewTimeline'
import { HospitalStatusBadge, SyntheticBadge } from '../../components/hospital/StatusBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { toApiError } from '../../services/api'
import {
  getHospitalForReview,
  getHospitalReviewHistory,
  reviewHospital,
} from '../../services/verification.service'
import type { HospitalReviewDecision } from '../../types/hospital'
import { formatDateTime } from '../../utils/format'

const DECISIONS: Record<
  HospitalReviewDecision,
  { label: string; title: string; field: string; minLength: number; tone: 'primary' | 'danger'; help: string }
> = {
  start_review: {
    label: 'Start review',
    title: 'Start reviewing this hospital?',
    field: 'Internal note (optional, shared with the hospital)',
    minLength: 0,
    tone: 'primary',
    help: 'The hospital shows as “under review” and its profile is locked until you decide.',
  },
  approve: {
    label: 'Approve',
    title: 'Approve this hospital?',
    field: 'Note to the hospital (optional)',
    minLength: 0,
    tone: 'primary',
    help: 'The hospital becomes visible to patients. Its name, type and ownership are then locked.',
  },
  request_changes: {
    label: 'Request changes',
    title: 'Request changes?',
    field: 'What needs to change (required)',
    minLength: 1,
    tone: 'primary',
    help: 'The hospital administrator sees your notes, edits the profile and resubmits.',
  },
  reject: {
    label: 'Reject',
    title: 'Reject this registration?',
    field: 'Reason for rejection (required, at least 10 characters)',
    minLength: 10,
    tone: 'danger',
    help: 'Rejection is final for this registration. The reason is shown to the hospital.',
  },
}

const ICONS = { start_review: Search, approve: CircleCheck, request_changes: PencilLine, reject: CircleX }

export default function HospitalReviewPage() {
  const { hospitalId = '' } = useParams()
  const detail = useAsyncData(() => getHospitalForReview(hospitalId), [hospitalId])
  const history = useAsyncData(() => getHospitalReviewHistory(hospitalId), [hospitalId])
  const [decision, setDecision] = useState<HospitalReviewDecision | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  if (detail.loading && !detail.data) return <LoadingBlock label="Loading registration…" />
  if (detail.error) return <ErrorBlock error={detail.error} onRetry={detail.reload} />
  if (!detail.data) return null
  const hospital = detail.data

  return (
    <div className="space-y-6">
      <Link to="/verification" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-700">
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to the queue
      </Link>
      <PageHeader
        title={hospital.name}
        badges={
          <>
            <HospitalStatusBadge status={hospital.verification_status} />
            {hospital.is_simulated && <SyntheticBadge />}
          </>
        }
        description={`${hospital.city}, ${hospital.state}`}
      />
      {notice && <Alert tone="success">{notice}</Alert>}

      <Card className="p-5">
        <h2 className="font-semibold text-slate-900">Decision</h2>
        {hospital.allowed_actions.length === 0 ? (
          <p className="mt-1 text-sm text-slate-600">
            No decision is possible in the current status ({hospital.verification_status.replace('_', ' ')}).
          </p>
        ) : (
          <div className="mt-3 flex flex-wrap gap-2">
            {hospital.allowed_actions.map((action) => {
              const Icon = ICONS[action]
              return (
                <Button
                  key={action}
                  variant={action === 'reject' ? 'danger' : action === 'approve' || action === 'start_review' ? 'primary' : 'secondary'}
                  onClick={() => setDecision(action)}
                >
                  <Icon className="size-4" aria-hidden="true" />
                  {DECISIONS[action].label}
                </Button>
              )
            })}
          </div>
        )}
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="mb-4 font-semibold text-slate-900">Submitted details</h2>
          <HospitalFacts hospital={hospital} />
          {hospital.description && <p className="mt-4 text-sm text-slate-700">{hospital.description}</p>}
        </Card>
        <div className="space-y-6">
          <Card className="p-5">
            <h2 className="mb-3 font-semibold text-slate-900">Administrators</h2>
            <ul className="space-y-2 text-sm">
              {hospital.administrators.map((admin) => (
                <li key={admin.id}>
                  <p className="font-medium text-slate-900">{admin.full_name}</p>
                  <p className="text-slate-600">
                    {admin.email}
                    {admin.phone && ` · ${admin.phone}`} · since {formatDateTime(admin.created_at)}
                  </p>
                </li>
              ))}
            </ul>
          </Card>
          <Card className="p-5">
            <h2 className="mb-4 font-semibold text-slate-900">Verification history</h2>
            {history.error ? (
              <ErrorBlock error={history.error} onRetry={history.reload} />
            ) : history.data ? (
              <ReviewTimeline entries={history.data} />
            ) : (
              <LoadingBlock />
            )}
          </Card>
        </div>
      </div>

      {decision && (
        <ReasonDialog
          title={DECISIONS[decision].title}
          label={DECISIONS[decision].field}
          confirmLabel={DECISIONS[decision].label}
          minLength={DECISIONS[decision].minLength}
          tone={DECISIONS[decision].tone}
          onCancel={() => setDecision(null)}
          onSubmit={async (text) => {
            try {
              const updated = await reviewHospital(hospital.id, {
                action: decision,
                ...(decision === 'reject' ? { rejection_reason: text } : text ? { notes: text } : {}),
              })
              detail.setData(updated)
            } catch (caught) {
              throw toApiError(caught)
            }
            setNotice(`Decision recorded: ${DECISIONS[decision].label}.`)
            setDecision(null)
            history.reload()
          }}
        >
          {DECISIONS[decision].help}
        </ReasonDialog>
      )}
    </div>
  )
}
