import { useNow } from '../../hooks/useNow'
import { currentFreshness } from '../../utils/freshness'
import {
  BadgeCheck,
  Building2,
  CircleCheck,
  CircleHelp,
  CircleX,
  Clock,
  ClockAlert,
  FlaskConical,
  Hourglass,
  PencilLine,
  Search,
  ShieldAlert,
  ShieldCheck,
  ShieldEllipsis,
  TriangleAlert,
  type LucideIcon,
} from 'lucide-react'
import {
  AVAILABILITY_LABELS,
  HOSPITAL_STATUS_LABELS,
  type HospitalVerificationStatus,
  type SpecialistAvailability,
} from '../../types/hospital'
import {
  FRESHNESS_LABELS,
  OPERATIONAL_LABELS,
  RESOURCE_VERIFICATION_LABELS,
  type FreshnessStatus,
  type OperationalStatus,
  type ResourceVerificationStatus,
} from '../../types/resource'
import { Badge, type BadgeTone } from '../ui/Badge'

const HOSPITAL_STATUS: Record<HospitalVerificationStatus, [BadgeTone, LucideIcon]> = {
  pending: ['neutral', Hourglass],
  under_review: ['info', Search],
  approved: ['success', BadgeCheck],
  rejected: ['danger', CircleX],
  changes_requested: ['warning', PencilLine],
}

export function HospitalStatusBadge({ status }: { status: HospitalVerificationStatus }) {
  const [tone, icon] = HOSPITAL_STATUS[status]
  return <Badge tone={tone} icon={icon} label={HOSPITAL_STATUS_LABELS[status]} context="Hospital verification" />
}

// Freshness uses clock icons and verification uses shield icons, so the two
// independent statuses are never confused, even without colour.
const FRESHNESS: Record<FreshnessStatus, [BadgeTone, LucideIcon]> = {
  fresh: ['success', Clock],
  aging: ['warning', Clock],
  stale: ['danger', ClockAlert],
  unknown: ['neutral', CircleHelp],
}

/**
 * Pass ``updatedAt`` to keep the label current as time passes (a resource becomes
 * stale without any update event); without it the server's label is shown as is.
 */
export function FreshnessBadge({ status, updatedAt }: { status: FreshnessStatus; updatedAt?: string | null }) {
  const now = useNow()
  const shown = currentFreshness(status, updatedAt, now)
  const [tone, icon] = FRESHNESS[shown]
  return (
    <Badge
      tone={tone}
      icon={icon}
      label={FRESHNESS_LABELS[shown]}
      context="Data freshness"
      title="How recently the availability was reported. Not the same as verification."
    />
  )
}

const RESOURCE_VERIFICATION: Record<ResourceVerificationStatus, [BadgeTone, LucideIcon]> = {
  hospital_reported: ['neutral', Building2],
  pending_verification: ['info', ShieldEllipsis],
  verified: ['success', ShieldCheck],
  disputed: ['danger', ShieldAlert],
}

export function ResourceVerificationBadge({ status }: { status: ResourceVerificationStatus }) {
  const [tone, icon] = RESOURCE_VERIFICATION[status]
  return (
    <Badge
      tone={tone}
      icon={icon}
      label={RESOURCE_VERIFICATION_LABELS[status]}
      context="Verification"
      title="Whether HealthGrid staff checked this resource's capacity."
    />
  )
}

const OPERATIONAL: Record<OperationalStatus, [BadgeTone, LucideIcon]> = {
  operational: ['success', CircleCheck],
  limited: ['warning', TriangleAlert],
  unavailable: ['danger', CircleX],
}

export function OperationalBadge({ status }: { status: OperationalStatus }) {
  const [tone, icon] = OPERATIONAL[status]
  return <Badge tone={tone} icon={icon} label={OPERATIONAL_LABELS[status]} context="Status" />
}

const AVAILABILITY: Record<SpecialistAvailability, BadgeTone> = {
  on_duty: 'success',
  on_call: 'info',
  off_duty: 'neutral',
}

export function SpecialistAvailabilityBadge({ status }: { status: SpecialistAvailability }) {
  return <Badge tone={AVAILABILITY[status]} label={AVAILABILITY_LABELS[status]} context="Availability" />
}

export function ActiveBadge({ active }: { active: boolean }) {
  return active ? (
    <Badge tone="success" icon={CircleCheck} label="Active" />
  ) : (
    <Badge tone="neutral" icon={CircleX} label="Inactive" />
  )
}

export function SyntheticBadge() {
  return (
    <Badge
      tone="warning"
      icon={FlaskConical}
      label="Synthetic demo data"
      title="Simulated data for development and demonstration."
    />
  )
}
