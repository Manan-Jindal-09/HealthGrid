"""Catalogue of audit actions. Add new actions here (and to docs/AUDIT_LOGGING.md).

Names are ``<domain>.<past-tense event>``. The domain prefix is used for access
scoping (see ``VERIFICATION_ACTIONS`` and ``SECURITY_ACTIONS``).
"""

from enum import StrEnum


class AuditAction(StrEnum):
    # Authentication and accounts
    LOGIN_SUCCEEDED = "auth.login_succeeded"
    LOGIN_FAILED = "auth.login_failed"
    LOGOUT = "auth.logout"
    PASSWORD_CHANGED = "auth.password_changed"
    PASSWORD_RESET_COMPLETED = "auth.password_reset_completed"
    REFRESH_TOKEN_REUSED = "auth.refresh_token_reused"
    PATIENT_REGISTERED = "auth.patient_registered"
    OPERATOR_REGISTERED = "auth.operator_registered"
    VERIFICATION_STAFF_CREATED = "auth.verification_staff_created"
    ACCOUNT_ACTIVATED = "auth.account_activated"
    ACCOUNT_DEACTIVATED = "auth.account_deactivated"
    # Hospitals
    HOSPITAL_REGISTERED = "hospital.registered"
    HOSPITAL_PROFILE_UPDATED = "hospital.profile_updated"
    HOSPITAL_RESUBMITTED = "hospital.resubmitted"
    HOSPITAL_VERIFICATION_REVIEWED = "hospital.verification_reviewed"
    # Resources
    RESOURCE_CREATED = "resource.created"
    RESOURCE_AVAILABILITY_UPDATED = "resource.availability_updated"
    RESOURCE_DETAILS_UPDATED = "resource.details_updated"
    RESOURCE_DEACTIVATED = "resource.deactivated"
    RESOURCE_REACTIVATED = "resource.reactivated"
    RESOURCE_VERIFICATION_REQUESTED = "resource.verification_requested"
    RESOURCE_VERIFICATION_REVIEWED = "resource.verification_reviewed"
    # Emergency requests
    EMERGENCY_CREATED = "emergency.created"
    EMERGENCY_HOSPITAL_SELECTED = "emergency.hospital_selected"
    EMERGENCY_ACCEPTED = "emergency.accepted"
    EMERGENCY_DECLINED = "emergency.declined"
    EMERGENCY_CANCELLED = "emergency.cancelled"
    EMERGENCY_COMPLETED = "emergency.completed"
    EMERGENCY_EXPIRED = "emergency.expired"
    # Matching
    MATCHING_RUN_GENERATED = "matching.run_generated"
    # Ambulance trips
    AMBULANCE_DISPATCHED = "ambulance.dispatched"
    AMBULANCE_ASSIGNMENT_STATUS_CHANGED = "ambulance.assignment_status_changed"
    AMBULANCE_TRACKING_STARTED = "ambulance.tracking_started"
    AMBULANCE_TRACKING_STOPPED = "ambulance.tracking_stopped"
    AMBULANCE_DESTINATION_UPDATED = "ambulance.destination_updated"
    # Destination changes
    DESTINATION_CHANGE_REQUESTED = "destination_change.requested"
    DESTINATION_CHANGE_APPROVED = "destination_change.approved"
    DESTINATION_CHANGE_REJECTED = "destination_change.rejected"
    DESTINATION_CHANGE_CANCELLED = "destination_change.cancelled"
    DESTINATION_CHANGE_SUPERSEDED = "destination_change.superseded"
    # Discovered hospitals (Part 10): linking external records to registered hospitals
    DISCOVERY_HOSPITAL_LINKED = "discovery.hospital_linked"
    DISCOVERY_POSSIBLE_DUPLICATE = "discovery.possible_duplicate"
    DISCOVERY_LINK_CONFIRMED = "discovery.link_confirmed"
    DISCOVERY_LINK_DISMISSED = "discovery.link_dismissed"
    DISCOVERY_RECORD_DISPUTED = "discovery.record_disputed"


# Events about the verification domain: what verification staff may read.
VERIFICATION_ACTIONS = frozenset(
    {
        AuditAction.HOSPITAL_REGISTERED,
        AuditAction.HOSPITAL_RESUBMITTED,
        AuditAction.HOSPITAL_VERIFICATION_REVIEWED,
        AuditAction.RESOURCE_VERIFICATION_REQUESTED,
        AuditAction.RESOURCE_VERIFICATION_REVIEWED,
        AuditAction.DISCOVERY_HOSPITAL_LINKED,
        AuditAction.DISCOVERY_POSSIBLE_DUPLICATE,
        AuditAction.DISCOVERY_LINK_CONFIRMED,
        AuditAction.DISCOVERY_LINK_DISMISSED,
        AuditAction.DISCOVERY_RECORD_DISPUTED,
    }
)

# Account and session events: never returned by the web API (CLI ``audit-log`` only).
SECURITY_ACTIONS = frozenset(a for a in AuditAction if a.value.startswith("auth."))


class AuditOutcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
