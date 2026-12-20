"""Central authorization policy: roles, permissions and the role -> permission matrix.

Two layers of authorization are used everywhere in HealthGrid:

1. **Permission (what kind of action)** - checked with ``require_permission``.
   Example: only roles holding ``resource:manage_own`` may call resource-update APIs.
2. **Ownership (which record)** - checked by ownership dependencies such as
   ``require_hospital_ownership``. Example: a hospital admin holds
   ``resource:manage_own`` but only for *their own* hospital.

Both checks run on the backend. Hiding a button in the frontend is never security.
Permissions marked "Stage N" are defined now so the matrix is complete, and are
enforced by the endpoints those stages add.
"""

from enum import StrEnum


class UserRole(StrEnum):
    PATIENT = "patient"
    HOSPITAL_ADMIN = "hospital_admin"
    AMBULANCE_OPERATOR = "ambulance_operator"
    VERIFICATION_STAFF = "verification_staff"


class Permission(StrEnum):
    # ----- Every signed-in user -----
    PROFILE_READ_OWN = "profile:read_own"
    PROFILE_UPDATE_OWN = "profile:update_own"
    PASSWORD_CHANGE_OWN = "password:change_own"

    # ----- Patient -----
    PATIENT_PROFILE_READ_OWN = "patient_profile:read_own"
    EMERGENCY_CREATE = "emergency:create"  # Stage 4
    EMERGENCY_READ_OWN = "emergency:read_own"  # Stage 4
    HOSPITAL_SEARCH = "hospital:search"  # Stage 4
    RESOURCE_READ_PUBLIC = "resource:read_public"  # Stage 4
    MATCHING_RUN_OWN = "matching:run_own"  # Stage 6: recommendations for own requests
    AMBULANCE_REQUEST = "ambulance:request"  # Stage 7

    # ----- Hospital admin (always scoped to their own hospital) -----
    HOSPITAL_MANAGE_OWN = "hospital:manage_own"  # Stage 3
    DEPARTMENT_MANAGE_OWN = "department:manage_own"  # Stage 3
    SPECIALIST_MANAGE_OWN = "specialist:manage_own"  # Stage 3
    RESOURCE_MANAGE_OWN = "resource:manage_own"  # Stage 3
    EMERGENCY_READ_HOSPITAL = "emergency:read_hospital"  # Stage 4/5
    EMERGENCY_RESPOND_HOSPITAL = "emergency:respond_hospital"  # Stage 4/5
    AMBULANCE_FLEET_MANAGE_OWN = "ambulance:fleet_manage_own"  # Stage 7: own fleet + crews
    AMBULANCE_DISPATCH_OWN = "ambulance:dispatch_own"  # Stage 7: own fleet to own requests
    AUDIT_READ_HOSPITAL = "audit:read_hospital"  # Stage 9: audit events about own hospital

    # ----- Ambulance operator (always scoped to their own ambulance) -----
    AMBULANCE_READ_OWN = "ambulance:read_own"  # Stage 7
    AMBULANCE_STATUS_UPDATE_OWN = "ambulance:status_update_own"  # Stage 7
    AMBULANCE_LOCATION_UPDATE_OWN = "ambulance:location_update_own"  # Stage 7
    ASSIGNMENT_RESPOND_OWN = "assignment:respond_own"  # Stage 7
    ASSIGNMENT_STATUS_UPDATE_OWN = "assignment:status_update_own"  # Stage 7

    # ----- Verification staff (review only; cannot edit hospital data) -----
    VERIFICATION_HOSPITAL_REVIEW = "verification:hospital_review"  # Stage 3
    VERIFICATION_RESOURCE_REVIEW = "verification:resource_review"  # Stage 3
    AUDIT_READ_VERIFICATION = "audit:read_verification"  # Stage 9: verification-domain events


_SELF_SERVICE = frozenset(
    {Permission.PROFILE_READ_OWN, Permission.PROFILE_UPDATE_OWN, Permission.PASSWORD_CHANGE_OWN}
)

ROLE_PERMISSIONS: dict[UserRole, frozenset[Permission]] = {
    UserRole.PATIENT: _SELF_SERVICE
    | {
        Permission.PATIENT_PROFILE_READ_OWN,
        Permission.EMERGENCY_CREATE,
        Permission.EMERGENCY_READ_OWN,
        Permission.HOSPITAL_SEARCH,
        Permission.RESOURCE_READ_PUBLIC,
        Permission.MATCHING_RUN_OWN,
        Permission.AMBULANCE_REQUEST,
    },
    UserRole.HOSPITAL_ADMIN: _SELF_SERVICE
    | {
        Permission.HOSPITAL_MANAGE_OWN,
        Permission.DEPARTMENT_MANAGE_OWN,
        Permission.SPECIALIST_MANAGE_OWN,
        Permission.RESOURCE_MANAGE_OWN,
        Permission.EMERGENCY_READ_HOSPITAL,
        Permission.EMERGENCY_RESPOND_HOSPITAL,
        Permission.AMBULANCE_FLEET_MANAGE_OWN,
        Permission.AMBULANCE_DISPATCH_OWN,
        Permission.AUDIT_READ_HOSPITAL,
        Permission.HOSPITAL_SEARCH,
        Permission.RESOURCE_READ_PUBLIC,
    },
    UserRole.AMBULANCE_OPERATOR: _SELF_SERVICE
    | {
        Permission.AMBULANCE_READ_OWN,
        Permission.AMBULANCE_STATUS_UPDATE_OWN,
        Permission.AMBULANCE_LOCATION_UPDATE_OWN,
        Permission.ASSIGNMENT_RESPOND_OWN,
        Permission.ASSIGNMENT_STATUS_UPDATE_OWN,
    },
    UserRole.VERIFICATION_STAFF: _SELF_SERVICE
    | {
        Permission.VERIFICATION_HOSPITAL_REVIEW,
        Permission.VERIFICATION_RESOURCE_REVIEW,
        Permission.AUDIT_READ_VERIFICATION,
        Permission.HOSPITAL_SEARCH,
        Permission.RESOURCE_READ_PUBLIC,
    },
}

# Roles a person may give themselves through a public sign-up form.
PUBLIC_SELF_REGISTRATION_ROLES = frozenset({UserRole.PATIENT})


def permissions_for(role: UserRole) -> frozenset[Permission]:
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(role: UserRole, permission: Permission) -> bool:
    return permission in permissions_for(role)
