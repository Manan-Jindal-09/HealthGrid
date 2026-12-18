import {
  Ambulance,
  BadgeCheck,
  CircleOff,
  CircleX,
  Clock,
  Hospital,
  Hourglass,
  MapPin,
  MapPinOff,
  Navigation,
  PauseCircle,
  ShieldAlert,
  UserCheck,
  Wrench,
  type LucideIcon,
} from 'lucide-react'
import {
  AMBULANCE_STATUS_LABELS,
  ASSIGNMENT_STATUS_LABELS,
  OPERATOR_STATUS_LABELS,
  type AmbulanceStatus,
  type AssignmentStatus,
  type LastLocation,
  type OperatorStatus,
} from '../../types/ambulance'
import { Badge, type BadgeTone } from '../ui/Badge'
import { formatAge, locationAge } from '../../utils/location'
import { useTicker } from './useTicker'

const ASSIGNMENT: Record<AssignmentStatus, [BadgeTone, LucideIcon]> = {
  pending_operator_acceptance: ['warning', Hourglass],
  accepted: ['info', UserCheck],
  rejected: ['danger', CircleX],
  en_route_to_pickup: ['info', Navigation],
  arrived_at_pickup: ['info', MapPin],
  patient_onboard: ['info', Ambulance],
  en_route_to_hospital: ['info', Navigation],
  arrived_at_hospital: ['success', Hospital],
  completed: ['success', BadgeCheck],
  cancelled: ['neutral', CircleOff],
}

export function AssignmentStatusBadge({ status }: { status: AssignmentStatus }) {
  const [tone, icon] = ASSIGNMENT[status]
  return <Badge tone={tone} icon={icon} label={ASSIGNMENT_STATUS_LABELS[status]} context="Trip status" />
}

const AMBULANCE: Record<AmbulanceStatus, [BadgeTone, LucideIcon]> = {
  available: ['success', BadgeCheck],
  assigned: ['warning', Hourglass],
  en_route_to_pickup: ['info', Navigation],
  at_pickup: ['info', MapPin],
  transporting: ['info', Ambulance],
  at_hospital: ['info', Hospital],
  out_of_service: ['danger', Wrench],
}

export function AmbulanceStatusBadge({ status }: { status: AmbulanceStatus }) {
  const [tone, icon] = AMBULANCE[status]
  return <Badge tone={tone} icon={icon} label={AMBULANCE_STATUS_LABELS[status]} context="Ambulance status" />
}

const OPERATOR: Record<OperatorStatus, [BadgeTone, LucideIcon]> = {
  available: ['success', UserCheck],
  assigned: ['warning', Hourglass],
  on_trip: ['info', Navigation],
  offline: ['neutral', PauseCircle],
  suspended: ['danger', ShieldAlert],
}

export function OperatorStatusBadge({ status }: { status: OperatorStatus }) {
  const [tone, icon] = OPERATOR[status]
  return <Badge tone={tone} icon={icon} label={OPERATOR_STATUS_LABELS[status]} context="Operator status" />
}

/**
 * "Live" only while fixes keep arriving; otherwise "Last known position" with its age.
 * Never shows an old position as live.
 */
export function LocationFreshness({
  location,
  staleAfterSeconds,
}: {
  location: LastLocation | null
  staleAfterSeconds: number
}) {
  const now = useTicker(5000)
  if (!location) {
    return <Badge tone="neutral" icon={MapPinOff} label="No location received yet" context="Ambulance location" />
  }
  const age = locationAge(location, now)
  if (age > staleAfterSeconds) {
    return (
      <Badge
        tone="warning"
        icon={Clock}
        label={`Last known position · ${formatAge(age)}`}
        context="Ambulance location"
      />
    )
  }
  return <Badge tone="success" icon={Navigation} label={`Live · updated ${formatAge(age)}`} context="Ambulance location" />
}
