import type { Recommendation } from '../../types/matching'
import { FRESHNESS_LABELS, OPERATIONAL_LABELS, RESOURCE_VERIFICATION_LABELS } from '../../types/resource'
import { Card } from '../ui/Card'

/** Side-by-side comparison of up to three shortlisted hospitals (reported data only). */
export function RecommendationComparison({ items, onClear }: { items: Recommendation[]; onClear: () => void }) {
  const requirementKeys = [...new Map(items.flatMap((r) => r.requirements.map((q) => [q.key, q.label]))).entries()]
  const rows: { label: string; cell: (r: Recommendation) => string }[] = [
    { label: 'Match score', cell: (r) => `${r.overall_score.toFixed(1)} / 100` },
    { label: 'Distance (straight line)', cell: (r) => (r.distance.distance_km === null ? '—' : `${r.distance.distance_km} km`) },
    {
      label: 'Travel time (estimate)',
      cell: (r) => (r.eta ? `${Math.round(r.eta.duration_minutes)} min` : 'Not available'),
    },
    ...requirementKeys.flatMap(([key, label]) => [
      {
        label,
        cell: (r: Recommendation) => {
          const item = r.requirements.find((q) => q.key === key)
          if (!item?.resource_id) return 'No record'
          return item.tracking_mode === 'status' && item.operational_status
            ? OPERATIONAL_LABELS[item.operational_status]
            : `${item.available_quantity} of ${item.total_quantity} ${item.unit ?? ''}`.trim()
        },
      },
      {
        label: `${label}: freshness`,
        cell: (r: Recommendation) => {
          const item = r.requirements.find((q) => q.key === key)
          return item?.freshness_status ? FRESHNESS_LABELS[item.freshness_status] : '—'
        },
      },
      {
        label: `${label}: verification`,
        cell: (r: Recommendation) => {
          const item = r.requirements.find((q) => q.key === key)
          return item?.verification_status ? RESOURCE_VERIFICATION_LABELS[item.verification_status] : '—'
        },
      },
    ]),
    {
      label: 'Department',
      cell: (r) => r.department_match?.matched_department ?? (r.department_match ? 'Not found' : 'Not requested'),
    },
    {
      label: 'Specialists on duty / on call',
      cell: (r) =>
        r.department_match?.requested_specialization
          ? `${r.department_match.specialists_on_duty} / ${r.department_match.specialists_on_call}`
          : 'Not requested',
    },
    { label: 'Emergency services', cell: (r) => (r.hospital.emergency_services_available ? 'Listed' : 'Not listed') },
    { label: 'Data status', cell: (r) => (r.eligibility_status === 'eligible' ? 'Confirmed match' : 'Unconfirmed') },
  ]
  return (
    <Card className="overflow-x-auto p-4">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="font-semibold text-slate-900">Compare hospitals</h2>
        <button type="button" onClick={onClear} className="text-sm font-medium text-brand-700 hover:underline">
          Clear comparison
        </button>
      </div>
      <table className="w-full min-w-[32rem] text-left text-sm">
        <thead>
          <tr>
            <th scope="col" className="py-2 pr-3 font-medium text-slate-500">
              <span className="sr-only">Attribute</span>
            </th>
            {items.map((r) => (
              <th key={r.hospital.id} scope="col" className="py-2 pr-3 font-semibold text-slate-900">
                {r.hospital.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.label} className="border-t border-slate-200">
              <th scope="row" className="py-1.5 pr-3 font-normal text-slate-600">
                {row.label}
              </th>
              {items.map((r) => (
                <td key={r.hospital.id} className="py-1.5 pr-3 text-slate-900">
                  {row.cell(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
