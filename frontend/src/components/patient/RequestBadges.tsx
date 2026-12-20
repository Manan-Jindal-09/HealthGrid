import {
  Ban,
  CircleCheck,
  CircleX,
  Clock,
  Hourglass,
  Send,
  TimerOff,
  type LucideIcon,
} from 'lucide-react'
import { PRIORITY_LABELS, STATUS_LABELS, type EmergencyPriority, type EmergencyStatus } from '../../types/emergency'
import { Badge, type BadgeTone } from '../ui/Badge'

const STATUS: Record<EmergencyStatus, [BadgeTone, LucideIcon]> = {
  submitted: ['neutral', Send],
  pending_hospital_review: ['info', Hourglass],
  accepted: ['success', CircleCheck],
  declined: ['danger', CircleX],
  cancelled: ['neutral', Ban],
  completed: ['success', CircleCheck],
  expired: ['warning', TimerOff],
}

export function RequestStatusBadge({ status }: { status: EmergencyStatus }) {
  const [tone, icon] = STATUS[status]
  return <Badge tone={tone} icon={icon} label={STATUS_LABELS[status]} context="Request status" />
}

const PRIORITY: Record<EmergencyPriority, BadgeTone> = {
  critical: 'danger',
  high: 'warning',
  medium: 'info',
  low: 'neutral',
}

/** Always labelled as self-reported: it is not a clinical triage result. */
export function PriorityBadge({ priority }: { priority: EmergencyPriority }) {
  return (
    <Badge
      tone={PRIORITY[priority]}
      icon={Clock}
      label={`${PRIORITY_LABELS[priority]} (patient-reported)`}
      context="Urgency"
      title="Urgency reported by the patient. Not a medical assessment."
    />
  )
}
