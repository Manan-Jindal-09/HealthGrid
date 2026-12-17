import { AlertTriangle, CheckCircle2, Clock, MapPin, Route, Send } from 'lucide-react'
import { Link } from 'react-router'
import type { Recommendation, RequirementMatch } from '../../types/matching'
import { HOSPITAL_TYPE_LABELS, OWNERSHIP_LABELS } from '../../types/hospital'
import { Badge } from '../ui/Badge'
import { Button } from '../ui/Button'
import { Card } from '../ui/Card'
import { FreshnessBadge, OperationalBadge, ResourceVerificationBadge } from '../hospital/StatusBadges'

const STATE_LABELS: Record<RequirementMatch['state'], string> = {
  confirmed: 'Reported available',
  provisional: 'Not confirmed',
  unavailable: 'Not available',
  missing: 'No record',
}

export function RequirementLine({ item }: { item: RequirementMatch }) {
  const confirmed = item.state === 'confirmed'
  return (
    <li className="rounded-lg border border-slate-200 p-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-sm font-medium text-slate-900">{item.label}</span>
        <Badge
          tone={confirmed ? 'success' : 'warning'}
          icon={confirmed ? CheckCircle2 : AlertTriangle}
          label={STATE_LABELS[item.state]}
          context="Requirement"
        />
      </div>
      {item.resource_id && (
        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-600">
          {item.tracking_mode === 'status' && item.operational_status ? (
            <OperationalBadge status={item.operational_status} />
          ) : (
            <span>
              <strong className="text-slate-900">{item.available_quantity}</strong> of {item.total_quantity}{' '}
              {item.unit} available
            </span>
          )}
          {item.freshness_status && <FreshnessBadge status={item.freshness_status} updatedAt={item.last_updated_at} />}
          {item.verification_status && <ResourceVerificationBadge status={item.verification_status} />}
        </div>
      )}
    </li>
  )
}

export function ScoreBreakdown({ recommendation }: { recommendation: Recommendation }) {
  return (
    <details className="rounded-lg bg-slate-50 p-3 text-sm">
      <summary className="cursor-pointer font-medium text-slate-800">How this score was calculated</summary>
      <p className="mt-2 text-xs text-slate-600">
        Weighted mean of the parts that apply to your request (0–100). It shows how well the hospital&apos;s reported
        data matches the request; it is not a medical assessment.
      </p>
      <table className="mt-2 w-full text-left text-xs">
        <thead className="text-slate-500">
          <tr>
            <th scope="col" className="py-1 font-medium">Factor</th>
            <th scope="col" className="py-1 font-medium">Score</th>
            <th scope="col" className="py-1 font-medium">Share of total</th>
          </tr>
        </thead>
        <tbody>
          {recommendation.score_breakdown.map((dimension) => (
            <tr key={dimension.key} className="border-t border-slate-200">
              <th scope="row" className="py-1 font-normal text-slate-800">{dimension.label}</th>
              <td className="py-1">{dimension.score === null ? 'Not applicable' : dimension.score.toFixed(1)}</td>
              <td className="py-1">{Math.round(dimension.effective_weight * 100)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}

interface RecommendationCardProps {
  recommendation: Recommendation
  selected: boolean
  compared: boolean
  canCompare: boolean
  selectable: boolean
  onFocus: () => void
  onToggleCompare: () => void
  onSend: () => void
}

export function RecommendationCard({
  recommendation: r,
  selected,
  compared,
  canCompare,
  selectable,
  onFocus,
  onToggleCompare,
  onSend,
}: RecommendationCardProps) {
  const provisional = r.eligibility_status === 'provisional'
  return (
    <Card
      className={`p-4 ${selected ? 'ring-2 ring-brand-600' : ''}`}
      role="article"
      aria-label={`${provisional ? 'Unconfirmed' : 'Rank'} ${r.rank}: ${r.hospital.name}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <span
            className={`flex size-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
              provisional ? 'bg-slate-200 text-slate-700' : 'bg-brand-700 text-white'
            }`}
            aria-hidden="true"
          >
            {r.rank}
          </span>
          <div>
            <h3 className="font-semibold text-slate-900">
              <button type="button" onClick={onFocus} className="text-left hover:text-brand-700">
                {r.hospital.name}
              </button>
            </h3>
            <p className="text-xs text-slate-600">
              {HOSPITAL_TYPE_LABELS[r.hospital.hospital_type]} · {OWNERSHIP_LABELS[r.hospital.ownership_type]} ·{' '}
              {r.hospital.city}
            </p>
          </div>
        </div>
        <div className="text-right">
          <p className="text-2xl font-semibold text-slate-900">{r.overall_score.toFixed(1)}</p>
          <p className="text-xs text-slate-500">match score / 100</p>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-3 text-sm text-slate-700">
        <span className="inline-flex items-center gap-1">
          <MapPin className="size-4" aria-hidden="true" />
          {r.distance.distance_km === null ? 'Distance unknown' : `${r.distance.distance_km} km (straight line)`}
        </span>
        <span className="inline-flex items-center gap-1">
          {r.eta ? <Route className="size-4" aria-hidden="true" /> : <Clock className="size-4" aria-hidden="true" />}
          {r.eta
            ? `About ${Math.round(r.eta.duration_minutes)} min by road (${r.eta.route_distance_km} km, no live traffic)`
            : 'Travel time not available'}
        </span>
        {r.hospital.emergency_services_available && (
          <Badge tone="info" label="Emergency services listed" context="Hospital" />
        )}
      </div>

      <ul className="mt-3 grid gap-2 sm:grid-cols-2">
        {r.requirements.map((item) => (
          <RequirementLine key={item.key} item={item} />
        ))}
      </ul>

      {r.department_match && (
        <p className="mt-2 text-sm text-slate-700">
          {r.department_match.matched_department && `Department: ${r.department_match.matched_department}. `}
          {r.department_match.requested_specialization &&
            `Specialists: ${r.department_match.specialists_on_duty} on duty, ${r.department_match.specialists_on_call} on call.`}
        </p>
      )}

      {r.matching_reasons.length > 0 && (
        <div className="mt-3">
          <h4 className="text-xs font-semibold tracking-wide text-slate-500 uppercase">Why it is listed</h4>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-slate-700">
            {r.matching_reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      )}
      {r.warnings.length > 0 && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
          <h4 className="text-xs font-semibold tracking-wide text-amber-900 uppercase">Things to check</h4>
          <ul className="mt-1 list-disc space-y-0.5 pl-5 text-sm text-amber-900">
            {r.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-3">
        <ScoreBreakdown recommendation={r} />
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <label className="inline-flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            className="size-4 accent-brand-700"
            checked={compared}
            disabled={!compared && !canCompare}
            onChange={onToggleCompare}
          />
          Compare
        </label>
        <Link
          to={`/patient/hospitals/${r.hospital.id}`}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          View hospital
        </Link>
        {selectable && (
          <Button onClick={onSend}>
            <Send className="size-4" aria-hidden="true" />
            Send my request here
          </Button>
        )}
      </div>
    </Card>
  )
}
