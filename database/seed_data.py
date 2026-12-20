# ruff: noqa: E501  (scenario table is easier to read one hospital per block)
"""Seed SYNTHETIC hospitals around Pune for local development and demos (Stage 6).

Every record is fictional and flagged ``is_simulated``; names end in "(synthetic)".
It exists to exercise the matching engine with varied distances, quantities,
freshness and verification states. Nothing here is real hospital data or real
capacity, and no resource is marked "verified" (only staff decisions do that).

Run from backend/ with the project venv:

    .\\venv\\Scripts\\python.exe ..\\database\\seed_data.py
    .\\venv\\Scripts\\python.exe ..\\database\\seed_data.py --approve-as staff@example.com
    .\\venv\\Scripts\\python.exe ..\\database\\seed_data.py --refresh

- Safe to rerun: hospitals are keyed by registration number (SYN-PUNE-...) and are
  never duplicated. ``--refresh`` re-applies the scenario's quantities and update
  times to existing synthetic resources (writing history rows, as the app does).
- Without ``--approve-as`` hospitals stay "pending" (not visible to patients).
  With it, an existing verification-staff account approves them, with an audit row
  noting that this is synthetic seed data.
- Refuses to run in staging or production. Never runs at application startup.
"""

import argparse
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from geoalchemy2.elements import WKTElement  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.permissions import UserRole  # noqa: E402
from app.database.connection import SessionLocal  # noqa: E402
from app.database.models import (  # noqa: E402
    Department,
    HealthcareResource,
    HealthcareResourceHistory,
    Hospital,
    HospitalReviewAction,
    HospitalType,
    HospitalVerificationReview,
    HospitalVerificationStatus,
    OperationalStatus,
    OwnershipType,
    ResourceChangeType,
    ResourceDataSource,
    ResourceType,
    ResourceVerificationStatus,
    Specialist,
    SpecialistAvailability,
    TrackingMode,
    User,
)
from app.modules.resources.catalogue import kind_of  # noqa: E402

CENTRE = (18.5204, 73.8567)  # Pune
KM_LAT, KM_LON = 1 / 111.2, 1 / 105.4
RT, P = ResourceType, ResourceVerificationStatus


@dataclass
class Res:
    type: ResourceType
    total: int = 0
    occupied: int = 0
    minutes_ago: float | None = 5
    verification: ResourceVerificationStatus = P.HOSPITAL_REPORTED
    status: OperationalStatus | None = None


@dataclass
class Spec:
    hospital: str
    number: int
    km_north: float
    km_east: float
    hospital_type: HospitalType
    ownership: OwnershipType
    emergency: bool
    resources: list[Res]
    departments: dict[str, list[tuple[str, SpecialistAvailability]]] = field(default_factory=dict)


ON, CALL, OFF = (
    SpecialistAvailability.ON_DUTY,
    SpecialistAvailability.ON_CALL,
    SpecialistAvailability.OFF_DUTY,
)
OP, LIM = OperationalStatus.OPERATIONAL, OperationalStatus.LIMITED

SCENARIOS = [
    Spec("Riverside Multispecialty", 1, 2.5, 0.5, HospitalType.MULTISPECIALTY, OwnershipType.PRIVATE, True,
         [Res(RT.ICU_BED, 20, 14), Res(RT.OXYGEN_BED, 30, 21), Res(RT.VENTILATOR, 8, 5),
          Res(RT.EMERGENCY_DEPARTMENT, status=OP)],
         {"Cardiology": [("Cardiologist", ON)], "Emergency Medicine": [("Emergency physician", ON)]}),
    Spec("Deccan General", 2, 0.5, 4.0, HospitalType.GOVERNMENT, OwnershipType.GOVERNMENT, True,
         [Res(RT.ICU_BED, 10, 9), Res(RT.OXYGEN_CYLINDER, 50, 10, minutes_ago=60),
          Res(RT.EMERGENCY_DEPARTMENT, status=LIM)],
         {"General Medicine": [("General physician", ON)]}),
    Spec("Hillside Medical College", 3, -9.0, 1.0, HospitalType.MEDICAL_COLLEGE, OwnershipType.GOVERNMENT,
         True,
         [Res(RT.ICU_BED, 30, 20, minutes_ago=45, verification=P.PENDING_VERIFICATION),
          Res(RT.OXYGEN_BED, 40, 30), Res(RT.CT_SCANNER, 2, 0), Res(RT.EMERGENCY_DEPARTMENT, status=OP)],
         {"Cardiology": [("Cardiologist", CALL)], "Radiology": [("Radiologist", ON)]}),
    Spec("Lakeview Clinic", 4, 0.0, -3.0, HospitalType.CLINIC, OwnershipType.PRIVATE, False,
         [Res(RT.OXYGEN_CONCENTRATOR, 5, 1), Res(RT.GENERAL_BED, 12, 4)]),
    Spec("Old Town Hospital", 5, -4.0, -4.5, HospitalType.GENERAL, OwnershipType.TRUST, True,
         [Res(RT.ICU_BED, 12, 4, minutes_ago=300), Res(RT.OXYGEN_BED, 15, 5, minutes_ago=300),
          Res(RT.EMERGENCY_DEPARTMENT, status=OP, minutes_ago=300)]),
    Spec("Sunrise Trust Hospital", 6, 13.0, 7.0, HospitalType.GENERAL, OwnershipType.TRUST, True,
         [Res(RT.ICU_BED, 8, 8), Res(RT.OXYGEN_BED, 20, 5), Res(RT.EMERGENCY_DEPARTMENT, status=OP)]),
    Spec("Greenfield Super Specialty", 7, 18.0, -12.0, HospitalType.SUPER_SPECIALTY, OwnershipType.PRIVATE,
         True,
         [Res(RT.ICU_BED, 25, 10), Res(RT.OXYGEN_BED, 50, 20), Res(RT.VENTILATOR, 10, 4),
          Res(RT.MRI_SCANNER, 1, 0), Res(RT.CT_SCANNER, 2, 1), Res(RT.EMERGENCY_DEPARTMENT, status=OP)],
         {"Cardiology": [("Cardiologist", ON), ("Cardiologist", OFF)], "Neurology": [("Neurologist", ON)]}),
    Spec("Cantonment Care Centre", 8, 5.0, 2.0, HospitalType.GENERAL, OwnershipType.GOVERNMENT, True,
         [Res(RT.ICU_BED, 6, 4, minutes_ago=None), Res(RT.OXYGEN_BED, 10, 2),
          Res(RT.EMERGENCY_DEPARTMENT, status=OP)]),
]  # fmt: skip


def _apply(resource: HealthcareResource, spec: Res, now: datetime) -> None:
    is_status = kind_of(spec.type).tracking_mode is TrackingMode.STATUS
    resource.total_quantity = 0 if is_status else spec.total
    resource.occupied_quantity = 0 if is_status else spec.occupied
    resource.reserved_quantity = 0
    resource.out_of_service_quantity = 0
    resource.operational_status = spec.status if is_status else None
    resource.last_updated_at = (
        None if spec.minutes_ago is None else now - timedelta(minutes=spec.minutes_ago)
    )


def _history(resource: HealthcareResource, change: ResourceChangeType) -> HealthcareResourceHistory:
    return HealthcareResourceHistory(
        resource_id=resource.id,
        hospital_id=resource.hospital_id,
        changed_by=None,
        change_type=change,
        change_source=ResourceDataSource.HOSPITAL_ADMIN,
        new_total=resource.total_quantity,
        new_occupied=resource.occupied_quantity,
        new_reserved=resource.reserved_quantity,
        new_out_of_service=resource.out_of_service_quantity,
        new_available=resource.available_quantity,
        new_operational_status=resource.operational_status,
        change_reason="Synthetic seed data (development only).",
        resource_version=resource.version,
    )


def seed_hospitals(db: Session, *, staff: User | None, refresh: bool) -> tuple[int, int, int]:
    """Create (or refresh) the synthetic hospitals; approve them as ``staff`` if given.

    Returns ``(created, refreshed, approved)``. Commits. Used by seed_demo.py as well.
    """
    now = datetime.now(UTC)
    created = refreshed = approved = 0
    for spec in SCENARIOS:
        registration = f"SYN-PUNE-{spec.number:03d}"
        hospital = db.scalar(select(Hospital).where(Hospital.registration_number == registration))
        if hospital is None:
            lat = CENTRE[0] + spec.km_north * KM_LAT
            lon = CENTRE[1] + spec.km_east * KM_LON
            hospital = Hospital(
                name=f"{spec.hospital} (synthetic)",
                registration_number=registration,
                hospital_type=spec.hospital_type,
                ownership_type=spec.ownership,
                description="Synthetic demo record. Not a real hospital; capacity is simulated.",
                email=f"synthetic-{spec.number:03d}@example.com",
                phone="+91 20 0000 0000",
                address_line=f"{spec.number} Synthetic Road (simulated)",
                city="Pune",
                state="Maharashtra",
                postal_code="411001",
                location=WKTElement(f"POINT({lon} {lat})", srid=4326),
                open_24_hours=spec.emergency,
                emergency_services_available=spec.emergency,
                is_simulated=True,
            )
            db.add(hospital)
            db.flush()
            for department_name, people in spec.departments.items():
                department = Department(hospital_id=hospital.id, name=department_name)
                db.add(department)
                db.flush()
                for index, (specialization, availability) in enumerate(people, start=1):
                    db.add(
                        Specialist(
                            hospital_id=hospital.id,
                            department_id=department.id,
                            full_name=f"Dr. Synthetic {department_name[:4]}-{index}",
                            specialization=specialization,
                            qualification="Synthetic record",
                            experience_years=5 + index,
                            availability_status=availability,
                        )
                    )
            for res in spec.resources:
                kind = kind_of(res.type)
                resource = HealthcareResource(
                    hospital_id=hospital.id,
                    resource_type=res.type,
                    category=kind.category,
                    tracking_mode=kind.tracking_mode,
                    resource_name=kind.label,
                    unit=kind.unit,
                    verification_status=res.verification,
                    is_simulated=True,
                )
                _apply(resource, res, now)
                db.add(resource)
                db.flush()
                db.add(_history(resource, ResourceChangeType.CREATED))
            created += 1
        elif refresh:
            existing = {
                r.resource_type: r
                for r in db.scalars(
                    select(HealthcareResource).where(
                        HealthcareResource.hospital_id == hospital.id,
                        HealthcareResource.is_simulated,
                    )
                )
            }
            for res in spec.resources:
                resource = existing.get(res.type)
                if resource is None:
                    continue
                _apply(resource, res, now)
                resource.version += 1
                db.flush()
                db.add(_history(resource, ResourceChangeType.AVAILABILITY_UPDATED))
            refreshed += 1

        if staff and hospital.verification_status is not HospitalVerificationStatus.APPROVED:
            previous = hospital.verification_status
            hospital.verification_status = HospitalVerificationStatus.APPROVED
            hospital.verified_at = now
            hospital.verified_by = staff.id
            db.add(
                HospitalVerificationReview(
                    hospital_id=hospital.id,
                    actor_id=staff.id,
                    actor_role=UserRole.VERIFICATION_STAFF,
                    action=HospitalReviewAction.APPROVED,
                    previous_status=previous,
                    new_status=HospitalVerificationStatus.APPROVED,
                    review_notes="Synthetic seed data approved for local development only.",
                )
            )
            approved += 1
    db.commit()
    return created, refreshed, approved


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--approve-as", metavar="STAFF_EMAIL")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    if settings.environment in ("staging", "production"):
        sys.exit(f"Refusing to seed synthetic data in {settings.environment}.")

    with SessionLocal() as db:
        staff = None
        if args.approve_as:
            staff = db.scalar(
                select(User).where(
                    User.email == args.approve_as,
                    User.role == UserRole.VERIFICATION_STAFF,
                    User.is_active,
                )
            )
            if staff is None:
                sys.exit("--approve-as must name an active verification-staff account.")
        created, refreshed, approved = seed_hospitals(db, staff=staff, refresh=args.refresh)
    print(
        f"Synthetic hospitals: {created} created, {refreshed} refreshed, {approved} approved "
        f"({len(SCENARIOS)} in the scenario)."
    )


if __name__ == "__main__":
    main()
