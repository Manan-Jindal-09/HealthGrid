"""The fixed catalogue of resource types HealthGrid understands.

Each type belongs to one category and has a default unit and a tracking mode.
The server derives category and tracking mode from the type; clients never send
them. A fixed catalogue (rather than free-text types) keeps data comparable
across hospitals, which the matching engine (Stage 6) relies on.
"""

from dataclasses import dataclass

from app.database.models import ResourceCategory, ResourceType, TrackingMode

COUNT, STATUS = TrackingMode.COUNT, TrackingMode.STATUS


@dataclass(frozen=True)
class ResourceKind:
    type: ResourceType
    category: ResourceCategory
    label: str
    unit: str
    tracking_mode: TrackingMode
    description: str
    requires_custom_name: bool = False


_KINDS = [
    # General beds
    ResourceKind(ResourceType.GENERAL_BED, ResourceCategory.GENERAL_BEDS, "General ward beds",
                 "beds", COUNT, "Inpatient beds in general wards."),
    ResourceKind(ResourceType.ISOLATION_BED, ResourceCategory.GENERAL_BEDS, "Isolation beds",
                 "beds", COUNT, "Beds in isolation rooms or wards."),
    # ICU
    ResourceKind(ResourceType.ICU_BED, ResourceCategory.ICU_BEDS, "ICU beds", "beds", COUNT,
                 "Adult intensive care beds."),
    ResourceKind(ResourceType.NICU_BED, ResourceCategory.ICU_BEDS, "NICU beds", "beds", COUNT,
                 "Neonatal intensive care beds."),
    # Ventilators
    ResourceKind(ResourceType.VENTILATOR, ResourceCategory.VENTILATORS, "Ventilators", "units",
                 COUNT, "Mechanical ventilators."),
    # Oxygen
    ResourceKind(ResourceType.OXYGEN_BED, ResourceCategory.OXYGEN_SUPPORT,
                 "Oxygen-supported beds", "beds", COUNT, "Beds with piped or bedside oxygen."),
    ResourceKind(ResourceType.OXYGEN_CYLINDER, ResourceCategory.OXYGEN_SUPPORT,
                 "Oxygen cylinders", "cylinders", COUNT, "Filled oxygen cylinders."),
    ResourceKind(ResourceType.OXYGEN_CONCENTRATOR, ResourceCategory.OXYGEN_SUPPORT,
                 "Oxygen concentrators", "units", COUNT, "Oxygen concentrator machines."),
    # Diagnostics
    ResourceKind(ResourceType.CT_SCANNER, ResourceCategory.DIAGNOSTIC_EQUIPMENT, "CT scanners",
                 "machines", COUNT, "Computed tomography scanners."),
    ResourceKind(ResourceType.MRI_SCANNER, ResourceCategory.DIAGNOSTIC_EQUIPMENT,
                 "MRI scanners", "machines", COUNT, "Magnetic resonance imaging scanners."),
    ResourceKind(ResourceType.X_RAY, ResourceCategory.DIAGNOSTIC_EQUIPMENT, "X-ray machines",
                 "machines", COUNT, "Radiography units."),
    ResourceKind(ResourceType.ULTRASOUND, ResourceCategory.DIAGNOSTIC_EQUIPMENT,
                 "Ultrasound machines", "machines", COUNT, "Ultrasound / sonography units."),
    # Emergency facilities: an operational status, not a bed count
    ResourceKind(ResourceType.EMERGENCY_DEPARTMENT, ResourceCategory.EMERGENCY_FACILITIES,
                 "Emergency department", "facility", STATUS,
                 "Whether the emergency department is accepting patients."),
    ResourceKind(ResourceType.TRAUMA_CARE, ResourceCategory.EMERGENCY_FACILITIES,
                 "Trauma care", "facility", STATUS, "Trauma care readiness."),
    ResourceKind(ResourceType.CATH_LAB, ResourceCategory.EMERGENCY_FACILITIES,
                 "Cardiac catheterisation lab", "facility", STATUS,
                 "Cath lab availability for cardiac emergencies."),
    ResourceKind(ResourceType.BLOOD_BANK, ResourceCategory.EMERGENCY_FACILITIES, "Blood bank",
                 "facility", STATUS, "On-site blood bank service."),
    ResourceKind(ResourceType.AMBULANCE_SERVICE, ResourceCategory.EMERGENCY_FACILITIES,
                 "Hospital ambulance service", "facility", STATUS,
                 "The hospital's own ambulance service (a facility record only; "
                 "ambulance dispatch is a separate module)."),
    # Anything else the hospital wants to track by count
    ResourceKind(ResourceType.OTHER_EQUIPMENT, ResourceCategory.OTHER, "Other equipment",
                 "units", COUNT, "Other medical equipment; give it a descriptive name.",
                 requires_custom_name=True),
]  # fmt: skip

CATALOGUE: dict[ResourceType, ResourceKind] = {kind.type: kind for kind in _KINDS}

CATEGORY_LABELS: dict[ResourceCategory, str] = {
    ResourceCategory.GENERAL_BEDS: "General beds",
    ResourceCategory.ICU_BEDS: "ICU beds",
    ResourceCategory.VENTILATORS: "Ventilators",
    ResourceCategory.OXYGEN_SUPPORT: "Oxygen support",
    ResourceCategory.DIAGNOSTIC_EQUIPMENT: "Diagnostic equipment",
    ResourceCategory.EMERGENCY_FACILITIES: "Emergency facilities",
    ResourceCategory.OTHER: "Other equipment",
}
CATEGORY_ORDER: list[ResourceCategory] = list(CATEGORY_LABELS)


def kind_of(resource_type: ResourceType) -> ResourceKind:
    return CATALOGUE[resource_type]


def types_in(category: ResourceCategory) -> list[ResourceType]:
    return [kind.type for kind in _KINDS if kind.category is category]
