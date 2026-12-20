"""Requirement extraction: what a request needs, as resource types to look for.

This is the single place that maps request data to hospital resource types. It is a
configured, non-diagnostic mapping: the patient picks a request type and resource
categories themselves; nothing here interprets symptoms or free text. The mapping is
an engineering default that must be reviewed by qualified personnel before real use.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.core.exceptions import ValidationFailedError
from app.database.models import EmergencyRequestType, ResourceCategory, ResourceType
from app.modules.resources.catalogue import CATEGORY_LABELS, kind_of

RT, RC = ResourceType, ResourceCategory

# The request type the patient chose implies one resource category.
REQUEST_TYPE_CATEGORIES: dict[EmergencyRequestType, tuple[ResourceCategory, ...]] = {
    EmergencyRequestType.GENERAL_EMERGENCY: (RC.EMERGENCY_FACILITIES,),
    EmergencyRequestType.ICU_REQUIREMENT: (RC.ICU_BEDS,),
    EmergencyRequestType.HOSPITAL_ADMISSION: (RC.GENERAL_BEDS,),
    EmergencyRequestType.OXYGEN_SUPPORT: (RC.OXYGEN_SUPPORT,),
    EmergencyRequestType.VENTILATOR_SUPPORT: (RC.VENTILATORS,),
    EmergencyRequestType.DIAGNOSTIC_ASSISTANCE: (RC.DIAGNOSTIC_EQUIPMENT,),
    EmergencyRequestType.OTHER: (),
}

# Which resource types satisfy a category-level requirement. Deliberately narrow:
# "ICU beds" means adult ICU beds (neonatal ICU must be asked for by type), and
# "emergency facilities" means an emergency department, not a blood bank.
CATEGORY_TYPES: dict[ResourceCategory, frozenset[ResourceType]] = {
    RC.GENERAL_BEDS: frozenset({RT.GENERAL_BED}),
    RC.ICU_BEDS: frozenset({RT.ICU_BED}),
    RC.VENTILATORS: frozenset({RT.VENTILATOR}),
    RC.OXYGEN_SUPPORT: frozenset({RT.OXYGEN_BED, RT.OXYGEN_CYLINDER, RT.OXYGEN_CONCENTRATOR}),
    RC.DIAGNOSTIC_EQUIPMENT: frozenset({RT.CT_SCANNER, RT.MRI_SCANNER, RT.X_RAY, RT.ULTRASOUND}),
    RC.EMERGENCY_FACILITIES: frozenset({RT.EMERGENCY_DEPARTMENT}),
    RC.OTHER: frozenset(),  # free-form equipment cannot be compared across hospitals
}

# Specific resource types a patient may ask for, with common aliases.
_ALIASES: dict[ResourceType, tuple[str, ...]] = {
    RT.GENERAL_BED: ("general bed", "general ward bed", "ward bed"),
    RT.ISOLATION_BED: ("isolation bed", "isolation"),
    RT.ICU_BED: ("icu", "icu bed", "intensive care", "intensive care bed", "intensive care unit"),
    RT.NICU_BED: ("nicu", "nicu bed", "neonatal icu", "neonatal intensive care"),
    RT.VENTILATOR: ("ventilator", "mechanical ventilator", "ventilator support"),
    RT.OXYGEN_BED: ("oxygen bed", "oxygen supported bed"),
    RT.OXYGEN_CYLINDER: ("oxygen cylinder",),
    RT.OXYGEN_CONCENTRATOR: ("oxygen concentrator",),
    RT.CT_SCANNER: ("ct", "ct scan", "ct scanner", "computed tomography", "cat scan"),
    RT.MRI_SCANNER: ("mri", "mri scan", "mri scanner", "magnetic resonance imaging"),
    RT.X_RAY: ("x ray", "xray", "x ray machine", "radiography"),
    RT.ULTRASOUND: ("ultrasound", "sonography", "usg"),
    RT.EMERGENCY_DEPARTMENT: ("emergency department", "emergency room", "er", "casualty"),
    RT.TRAUMA_CARE: ("trauma care", "trauma centre", "trauma center"),
    RT.CATH_LAB: ("cath lab", "cardiac catheterisation lab", "cardiac catheterization lab"),
    RT.BLOOD_BANK: ("blood bank",),
}
ALIASES: dict[str, ResourceType] = {}
for _type, _names in _ALIASES.items():
    for _name in (*_names, _type.value):
        ALIASES[re.sub(r"[\s_\-]+", " ", _name).strip()] = _type
MATCHABLE_TYPES = frozenset(_ALIASES)


def normalize_resource_type(value: str) -> ResourceType:
    """``"CT-scan"``, ``"computed tomography"`` and ``"ct_scanner"`` all mean CT_SCANNER."""
    key = re.sub(r"[\s_\-]+", " ", value.casefold()).strip()
    try:
        return ALIASES[key]
    except KeyError:
        raise ValidationFailedError(
            f"Unknown or unsupported resource type: {value!r}.", field="resource_types"
        ) from None


@dataclass(frozen=True)
class Requirement:
    key: str  # "category:icu_beds" or "type:ct_scanner"
    label: str
    category: ResourceCategory
    resource_types: frozenset[ResourceType]
    source: Literal["request_type", "patient_selected", "criteria"]

    @property
    def is_emergency(self) -> bool:
        return RT.EMERGENCY_DEPARTMENT in self.resource_types


def extract_requirements(
    request_type: EmergencyRequestType,
    required_categories: list[str],
    extra_types: list[ResourceType],
) -> tuple[list[Requirement], list[str]]:
    """Requirements in a stable order, plus notes on requirements that cannot be
    matched automatically. A specific type replaces its broader category."""
    notes: list[str] = []
    categories: dict[ResourceCategory, Literal["request_type", "patient_selected"]] = {}
    for category in REQUEST_TYPE_CATEGORIES[request_type]:
        categories[category] = "request_type"
    for raw in required_categories:
        category = ResourceCategory(raw)
        categories.setdefault(category, "patient_selected")
    if ResourceCategory.OTHER in categories:
        del categories[ResourceCategory.OTHER]
        notes.append(
            "'Other equipment' cannot be matched automatically; contact hospitals to confirm."
        )

    typed: list[Requirement] = []
    for resource_type in dict.fromkeys(extra_types):  # de-duplicate, keep order
        kind = kind_of(resource_type)
        categories.pop(kind.category, None)
        typed.append(
            Requirement(
                key=f"type:{resource_type.value}",
                label=kind.label,
                category=kind.category,
                resource_types=frozenset({resource_type}),
                source="criteria",
            )
        )
    by_category = [
        Requirement(
            key=f"category:{category.value}",
            label=CATEGORY_LABELS[category],
            category=category,
            resource_types=CATEGORY_TYPES[category],
            source=source,
        )
        for category, source in sorted(categories.items(), key=lambda item: item[0].value)
    ]
    return by_category + typed, notes
