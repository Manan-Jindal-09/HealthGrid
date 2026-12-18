import { ArrowLeft } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { SyntheticBadge } from '../../components/hospital/StatusBadges'
import { Button } from '../../components/ui/Button'
import { ConfirmDialog } from '../../components/ui/ConfirmDialog'
import { EmptyBlock, ErrorBlock, LoadingBlock } from '../../components/ui/DataStates'
import { PageHeader } from '../../components/ui/PageHeader'
import { useAsyncData } from '../../hooks/useAsyncData'
import { decideLinkReview, listLinkReviews } from '../../services/discovery.service'
import { toApiError } from '../../services/api'
import { SOURCE_LABELS, hospitalDisplayName, type LinkCandidate } from '../../types/discovery'

type Decision = { candidate: LinkCandidate; decision: 'link' | 'keep_separate' }

/**
 * Hospitals found in public map data that may be the same facility as a registered
 * HealthGrid hospital. Automatic linking only happens for identical names within 150 m;
 * everything less certain waits here so nobody's listing is merged by mistake.
 */
export default function DuplicateReviewPage() {
  const reviews = useAsyncData(() => listLinkReviews(), [])
  const [pending, setPending] = useState<Decision | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function confirm() {
    if (!pending) return
    setBusy(true)
    setError(null)
    try {
      await decideLinkReview(pending.candidate.id, pending.decision)
      setPending(null)
      reviews.reload()
    } catch (caught) {
      setError(toApiError(caught).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-5">
      <Link to="/verification" className="inline-flex items-center gap-1 text-sm font-medium text-brand-700">
        <ArrowLeft className="size-4" aria-hidden="true" />
        Back to the verification queue
      </Link>
      <PageHeader
        title="Possible duplicates"
        description="External hospital records (OpenStreetMap) that may be the same facility as a registered hospital. Link them only when you are sure: a wrong link would show one hospital's HealthGrid data under another's map record."
      />
      {reviews.loading && !reviews.data ? (
        <LoadingBlock label="Loading possible duplicates…" />
      ) : reviews.error ? (
        <ErrorBlock error={reviews.error} onRetry={reviews.reload} />
      ) : !reviews.data?.length ? (
        <EmptyBlock title="No possible duplicates to review" />
      ) : (
        <table className="w-full overflow-hidden rounded-2xl border border-slate-200 bg-white text-left text-sm">
          <caption className="sr-only">Possible duplicates</caption>
          <thead className="bg-slate-50 text-xs uppercase text-slate-500">
            <tr>
              <th scope="col" className="px-4 py-3">External record</th>
              <th scope="col" className="px-4 py-3">Registered hospital</th>
              <th scope="col" className="px-4 py-3">Distance</th>
              <th scope="col" className="px-4 py-3">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {reviews.data.map((candidate) => (
              <tr key={candidate.id} className="border-t border-slate-100 align-top">
                <td className="px-4 py-3">
                  <p className="font-semibold text-slate-900">{hospitalDisplayName(candidate)}</p>
                  <p className="text-xs text-slate-600">
                    {[candidate.address, candidate.city].filter(Boolean).join(', ') || 'Address not recorded'}
                  </p>
                  <p className="text-xs text-slate-500">
                    {SOURCE_LABELS[candidate.source] ?? candidate.source} · {candidate.external_id}
                  </p>
                  {candidate.is_simulated && <SyntheticBadge />}
                </td>
                <td className="px-4 py-3">
                  <Link to={`/verification/hospitals/${candidate.candidate_hospital_id}`} className="font-semibold text-brand-700 hover:underline">
                    {candidate.candidate_hospital_name}
                  </Link>
                  <p className="text-xs text-slate-500">Status: {candidate.candidate_status.replace(/_/g, ' ')}</p>
                </td>
                <td className="px-4 py-3">{candidate.distance_m} m</td>
                <td className="space-x-2 whitespace-nowrap px-4 py-3 text-right">
                  <Button variant="secondary" onClick={() => setPending({ candidate, decision: 'keep_separate' })}>
                    Keep separate
                  </Button>
                  <Button onClick={() => setPending({ candidate, decision: 'link' })}>Same hospital</Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {pending && (
        <ConfirmDialog
          title={pending.decision === 'link' ? 'Link these records?' : 'Keep these records separate?'}
          confirmLabel={pending.decision === 'link' ? 'Link records' : 'Keep separate'}
          busy={busy}
          error={error}
          onConfirm={confirm}
          onCancel={() => {
            setPending(null)
            setError(null)
          }}
        >
          {pending.decision === 'link'
            ? `Patients will see one listing: “${pending.candidate.candidate_hospital_name}”, with the map record as an extra source.`
            : 'Both records stay listed separately, and this pair will not be suggested again.'}
        </ConfirmDialog>
      )}
    </div>
  )
}
