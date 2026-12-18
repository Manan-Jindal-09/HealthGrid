import type { UserRole } from './auth'

/** Mirrors ``AuditEntry`` (backend/app/modules/audit/schemas.py). */
export interface AuditEntry {
  id: number
  created_at: string
  action: string
  resource_type: string
  resource_id: string | null
  actor_role: UserRole | null
  actor_label: string
  outcome: 'success' | 'failure'
  description: string
  request_id: string | null
  details: Record<string, unknown>
}

export interface AuditQuery {
  action?: string
  resource_type?: string
  resource_id?: string
  request_id?: string
  date_from?: string
  date_to?: string
  page?: number
  page_size?: number
}

export const AUDIT_ACTION_LABELS: Record<string, string> = {
  'hospital.registered': 'Hospital registered',
  'hospital.profile_updated': 'Profile updated',
  'hospital.resubmitted': 'Registration resubmitted',
  'hospital.verification_reviewed': 'Hospital verification decision',
  'resource.created': 'Resource added',
  'resource.availability_updated': 'Availability updated',
  'resource.details_updated': 'Resource details updated',
  'resource.deactivated': 'Resource deactivated',
  'resource.reactivated': 'Resource reactivated',
  'resource.verification_requested': 'Resource verification requested',
  'resource.verification_reviewed': 'Resource verification decision',
  'emergency.created': 'Emergency request submitted',
  'emergency.hospital_selected': 'Request sent to hospital',
  'emergency.accepted': 'Request accepted',
  'emergency.declined': 'Request declined',
  'emergency.cancelled': 'Request cancelled',
  'emergency.completed': 'Request completed',
  'emergency.expired': 'Request expired',
  'matching.run_generated': 'Recommendations generated',
  'ambulance.dispatched': 'Ambulance dispatched',
  'ambulance.assignment_status_changed': 'Trip status changed',
  'ambulance.tracking_started': 'Location sharing started',
  'ambulance.tracking_stopped': 'Location sharing stopped',
  'ambulance.destination_updated': 'Trip destination changed',
  'destination_change.requested': 'Destination change requested',
  'destination_change.approved': 'Destination change approved',
  'destination_change.rejected': 'Destination change rejected',
  'destination_change.cancelled': 'Destination change withdrawn',
  'destination_change.superseded': 'Destination change closed automatically',
  'discovery.hospital_linked': 'Map record linked automatically',
  'discovery.possible_duplicate': 'Possible duplicate flagged',
  'discovery.link_confirmed': 'Duplicate confirmed and linked',
  'discovery.link_dismissed': 'Records kept separate',
  'discovery.record_disputed': 'Map record dispute changed',
}

export const HOSPITAL_AUDIT_FILTERS = [
  'resource.availability_updated',
  'resource.created',
  'emergency.accepted',
  'emergency.declined',
  'ambulance.dispatched',
  'ambulance.destination_updated',
  'destination_change.requested',
  'hospital.verification_reviewed',
]

export const VERIFICATION_AUDIT_FILTERS = [
  'hospital.registered',
  'hospital.resubmitted',
  'hospital.verification_reviewed',
  'resource.verification_requested',
  'resource.verification_reviewed',
  'discovery.possible_duplicate',
  'discovery.link_confirmed',
  'discovery.link_dismissed',
]
