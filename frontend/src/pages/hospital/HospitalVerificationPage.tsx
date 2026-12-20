import { Send } from 'lucide-react'
import { useState } from 'react'
import { HospitalFacts } from '../../components/hospital/HospitalFacts'
import { HospitalStatusAlert } from '../../components/hospital/HospitalStatusAlert'
import { ReasonDialog } from '../../components/hospital/ReasonDialog'
import { ReviewTimeline } from '../../components/hospital/ReviewTimeline'
import { HospitalStatusBadge } from '../../components/hospital/StatusBadges'
import { Alert } from '../../components/ui/Alert'
import { Button } from '../../components/ui/Button'
import { Card } from '../../components/ui/Card'
import { ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { useLiveReload } from '../../hooks/useRealtime'
import { toApiError } from '../../services/api'
import { getMyVerification, resubmitMyHospital } from '../../services/hospitals.service'

export default function HospitalVerificationPage() {
  const { data, error, loading, reload } = useAsyncData(getMyVerification, [])
  const [resubmitting, setResubmitting] = useState(false)
  useLiveReload(reload, { types: ['hospital.verification_changed'] })
  const [notice, setNotice] = useState<string | null>(null)

  if (loading && !data) return <LoadingBlock label="Loading verification status…" />
  if (error) return <ErrorBlock error={error} onRetry={reload} />
  if (!data) return null
  const { hospital, history, next_step } = data

  return (
    <div className="space-y-6">
      <PageHeader
        title="Verification"
        badges={<HospitalStatusBadge status={hospital.verification_status} />}
        description="HealthGrid verification staff check every hospital before patients can see it."
        actions={
          hospital.verification_status === 'changes_requested' && (
            <Button onClick={() => setResubmitting(true)}>
              <Send className="size-4" aria-hidden="true" />
              Resubmit for verification
            </Button>
          )
        }
      />
      {notice && <Alert tone="success">{notice}</Alert>}
      <HospitalStatusAlert hospital={hospital} />
      <Card className="p-5">
        <h2 className="font-semibold text-slate-900">Next step</h2>
        <p className="mt-1 text-sm text-slate-700">{next_step}</p>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5">
          <h2 className="mb-4 font-semibold text-slate-900">Status timeline</h2>
          <ReviewTimeline entries={history} />
        </Card>
        <Card className="p-5">
          <h2 className="mb-4 font-semibold text-slate-900">Submitted details</h2>
          <HospitalFacts hospital={hospital} />
        </Card>
      </div>

      {resubmitting && (
        <ReasonDialog
          title="Resubmit for verification?"
          label="Message to the reviewer (optional)"
          confirmLabel="Resubmit"
          minLength={0}
          onCancel={() => setResubmitting(false)}
          onSubmit={async (note) => {
            try {
              await resubmitMyHospital(note || null)
            } catch (caught) {
              throw toApiError(caught)
            }
            setResubmitting(false)
            setNotice('Resubmitted. Your hospital is back in the verification queue.')
            reload()
          }}
        >
          Make sure you have updated your profile as requested. The registration returns to the
          verification queue.
        </ReasonDialog>
      )}
    </div>
  )
}
