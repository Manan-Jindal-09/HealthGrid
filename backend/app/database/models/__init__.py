"""Model registry.

Import every model module here so ``Base.metadata`` knows about all tables.
Alembic's env.py imports this package, which is how autogenerate discovers
new tables. Each stage adds its models here.
"""

from app.database.base import Base
from app.database.models.ambulance import (
    ACTIVE_ASSIGNMENT_STATUSES,
    CLOSED_ASSIGNMENT_STATUSES,
    TRACKING_STATUSES,
    Ambulance,
    AmbulanceAssignment,
    AmbulanceAssignmentHistory,
    AmbulanceCapability,
    AmbulanceLocationHistory,
    AmbulanceOperator,
    AmbulanceStatus,
    AmbulanceType,
    AssignmentStatus,
    DestinationChangeRequest,
    DestinationChangeStatus,
    OperatorStatus,
)
from app.database.models.audit import AuditLog
from app.database.models.discovered_hospital import (
    DiscoveredHospital,
    DiscoveryLinkStatus,
    DiscoverySource,
)
from app.database.models.emergency import (
    ACTIVE_STATUSES,
    EmergencyPriority,
    EmergencyRequest,
    EmergencyRequestHistory,
    EmergencyRequestStatus,
    EmergencyRequestType,
)
from app.database.models.hospital import (
    Department,
    Hospital,
    HospitalReviewAction,
    HospitalType,
    HospitalVerificationReview,
    HospitalVerificationStatus,
    OwnershipType,
    Specialist,
    SpecialistAvailability,
)
from app.database.models.matching import HospitalMatchingRun
from app.database.models.patient import BloodGroup, Patient, PatientSex
from app.database.models.resource import (
    HealthcareResource,
    HealthcareResourceHistory,
    OperationalStatus,
    ResourceCategory,
    ResourceChangeType,
    ResourceDataSource,
    ResourceType,
    ResourceVerificationAction,
    ResourceVerificationReview,
    ResourceVerificationStatus,
    TrackingMode,
)
from app.database.models.user import User

__all__ = [
    "ACTIVE_ASSIGNMENT_STATUSES",
    "ACTIVE_STATUSES",
    "Ambulance",
    "AmbulanceAssignment",
    "AmbulanceAssignmentHistory",
    "AmbulanceCapability",
    "AmbulanceLocationHistory",
    "AmbulanceOperator",
    "AmbulanceStatus",
    "AmbulanceType",
    "AssignmentStatus",
    "AuditLog",
    "DiscoveredHospital",
    "DiscoveryLinkStatus",
    "DiscoverySource",
    "DestinationChangeRequest",
    "DestinationChangeStatus",
    "CLOSED_ASSIGNMENT_STATUSES",
    "OperatorStatus",
    "TRACKING_STATUSES",
    "Base",
    "EmergencyPriority",
    "EmergencyRequest",
    "EmergencyRequestHistory",
    "EmergencyRequestStatus",
    "EmergencyRequestType",
    "BloodGroup",
    "Department",
    "HealthcareResource",
    "HealthcareResourceHistory",
    "Hospital",
    "HospitalMatchingRun",
    "HospitalReviewAction",
    "HospitalType",
    "HospitalVerificationReview",
    "HospitalVerificationStatus",
    "OperationalStatus",
    "OwnershipType",
    "Patient",
    "PatientSex",
    "ResourceCategory",
    "ResourceChangeType",
    "ResourceDataSource",
    "ResourceType",
    "ResourceVerificationAction",
    "ResourceVerificationReview",
    "ResourceVerificationStatus",
    "Specialist",
    "SpecialistAvailability",
    "TrackingMode",
    "User",
]
