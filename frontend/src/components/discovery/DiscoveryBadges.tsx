import { AlertTriangle, BadgeCheck, CircleHelp, Clock, Database, MapPinned, ShieldAlert } from 'lucide-react'
import type { DiscoveryStatus, ProviderStatus } from '../../types/discovery'
import { DISCOVERY_STATUS_LABELS } from '../../types/discovery'
import { formatDateTime } from '../../utils/format'
import { Alert } from '../ui/Alert'
import { Badge } from '../ui/Badge'

const STATUS_STYLE = {
  verified_partner: { tone: 'success', icon: BadgeCheck },
  registered_pending_verification: { tone: 'warning', icon: Clock },
  discovered_unverified: { tone: 'info', icon: MapPinned },
  disputed: { tone: 'danger', icon: ShieldAlert },
} as const

/** HealthGrid participation (never about the external record's quality). Icon + text. */
export function DiscoveryStatusBadge({ status }: { status: DiscoveryStatus }) {
  const style = STATUS_STYLE[status]
  return <Badge tone={style.tone} icon={style.icon} label={DISCOVERY_STATUS_LABELS[status]} context="HealthGrid status" />
}

export function ResourcesUnknownBadge() {
  return <Badge tone="neutral" icon={CircleHelp} label="Resource availability unknown" />
}

export function DataQualityBadge({ value }: { value: number }) {
  const label = value >= 70 ? 'Detailed record' : value >= 40 ? 'Basic record' : 'Sparse record'
  return (
    <Badge
      tone="neutral"
      icon={Database}
      label={`${label} (${value}/100)`}
      context="External record completeness"
      title="How complete the public map record is (name, address, contact). Not verified by HealthGrid."
    />
  )
}

const PROVIDER_TONE = {
  fresh: 'success',
  cached: 'info',
  refreshing: 'info',
  stale: 'warning',
  unavailable: 'warning',
  disabled: 'info',
} as const

const PROVIDER_TITLE = {
  fresh: 'Hospital data refreshed just now',
  cached: 'Hospital data from an earlier refresh',
  refreshing: 'Looking for hospitals in public map data…',
  stale: 'Showing stored hospital data, which may be out of date',
  unavailable: 'Hospital map data could not be loaded',
  disabled: 'Automatic hospital discovery is off',
} as const

/** Where the external hospital list came from and how fresh it is. */
export function ProviderBanner({ provider }: { provider: ProviderStatus }) {
  return (
    <Alert tone={PROVIDER_TONE[provider.status]} title={PROVIDER_TITLE[provider.status]}>
      <p>{provider.message}</p>
      {provider.refreshed_at && (
        <p className="mt-1 text-xs">Last external data refresh: {formatDateTime(provider.refreshed_at)}</p>
      )}
      <p className="mt-1 text-xs">{provider.attribution}</p>
    </Alert>
  )
}

export function UnknownNote() {
  return (
    <p className="flex items-start gap-1.5 text-xs text-slate-600">
      <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-700" aria-hidden="true" />
      Beds, ICU, ventilators and other resources are not known for this hospital: it does not
      report them to HealthGrid. Call the hospital or emergency services before travelling.
    </p>
  )
}
