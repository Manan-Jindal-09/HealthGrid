# ruff: noqa: E501  (account and fleet tables read best one entry per line)
"""Seed a complete SYNTHETIC demonstration environment (Stage 8).

Builds on ``seed_data.py`` (8 synthetic hospitals around Pune) and adds one demo account
per role, a demo ambulance fleet and one demo emergency request, so every portal can be
shown end to end. Every record is fictional: names end in "(synthetic demo)", hospitals and
ambulances carry ``is_simulated``, e-mail addresses use the reserved example.com domain.

Run from backend/ with the project venv:

    .\\venv\\Scripts\\python.exe ..\\database\\seed_demo.py

- Safe to rerun: accounts are keyed by e-mail, ambulances by number, the demo request is
  created only while the demo patient has no active request. Nothing is duplicated.
- Demo password: ``DEMO_PASSWORD`` environment variable, otherwise the documented local
  default in docs/DEMO_SETUP.md. Existing demo accounts keep their current password.
- Refuses to run in staging or production. Never runs at application startup.
"""

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from seed_data import CENTRE, KM_LAT, KM_LON, seed_hospitals  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.geo import GeoPointIn, point  # noqa: E402
from app.core.permissions import UserRole  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.database.connection import SessionLocal  # noqa: E402
from app.database.models import (  # noqa: E402
    Ambulance,
    AmbulanceCapability,
    AmbulanceOperator,
    AmbulanceType,
    DiscoveredHospital,
    DiscoveryLinkStatus,
    DiscoverySource,
    EmergencyPriority,
    EmergencyRequest,
    EmergencyRequestStatus,
    EmergencyRequestType,
    Hospital,
    Patient,
    ResourceCategory,
    User,
)
from app.modules.auth.schemas import validate_password_strength  # noqa: E402
from app.modules.discovery.normalization import normalize_name  # noqa: E402
from app.modules.emergencies.schemas import EmergencyRequestCreate  # noqa: E402
from app.modules.emergencies.service import create_request  # noqa: E402

# Local development only. Documented in docs/DEMO_SETUP.md; override with DEMO_PASSWORD.
DEFAULT_DEMO_PASSWORD = "HealthGrid-Demo-2026"
DEMO_HOSPITAL = "SYN-PUNE-001"  # Riverside Multispecialty (synthetic)
# Stage 9: a second admin, so a destination change can be approved by another hospital.
SECOND_HOSPITAL = "SYN-PUNE-002"

ACCOUNTS = {
    "staff": ("demo.staff@example.com", "Verification Staff (synthetic demo)", UserRole.VERIFICATION_STAFF),
    "admin": ("demo.admin@example.com", "Hospital Admin (synthetic demo)", UserRole.HOSPITAL_ADMIN),
    "admin2": ("demo.admin2@example.com", "Second Hospital Admin (synthetic demo)", UserRole.HOSPITAL_ADMIN),
    "patient": ("demo.patient@example.com", "Asha Demo (synthetic demo)", UserRole.PATIENT),
    "operator": ("demo.operator@example.com", "Ravi Crew (synthetic demo)", UserRole.AMBULANCE_OPERATOR),
}  # fmt: skip

# Part 10: (external id, name, km north, km east of Pune centre, emergency tag, linked to
# the demo partner). Synthetic only: never real facilities.
DISCOVERED = (
    (
        "synthetic:demo-1",
        "Kothrud Community Hospital (synthetic, not on HealthGrid)",
        -1.5,
        -6.0,
        "yes",
        False,
    ),
    (
        "synthetic:demo-2",
        "Baner Road Hospital (synthetic, not on HealthGrid)",
        6.0,
        -5.0,
        None,
        False,
    ),
    ("synthetic:demo-3", "Riverside Multispecialty (synthetic)", 0, 0, "yes", True),
)

ACTIVE_STATUSES = (
    EmergencyRequestStatus.SUBMITTED,
    EmergencyRequestStatus.PENDING_HOSPITAL_REVIEW,
    EmergencyRequestStatus.ACCEPTED,
)


def _account(db, key: str, password_hash: str, hospital_id=None) -> tuple[User, bool]:  # type: ignore[no-untyped-def]
    email, name, role = ACCOUNTS[key]
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        return user, False
    user = User(
        email=email,
        password_hash=password_hash,
        full_name=name,
        role=role,
        hospital_id=hospital_id,
        phone="+91 90000 00000",
        is_active=True,
        is_email_verified=True,
    )
    db.add(user)
    db.flush()
    return user, True


def main() -> None:
    settings = get_settings()
    if settings.environment in ("staging", "production"):
        sys.exit(f"Refusing to seed demo data in {settings.environment}.")

    password = os.environ.get("DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    validate_password_strength(password)
    password_hash = hash_password(password)
    created: list[str] = []

    with SessionLocal() as db:
        staff, new = _account(db, "staff", password_hash)
        if new:
            created.append("verification staff")
        db.commit()

        # Hospitals (approved by the demo staff account, with an audit row).
        counts = seed_hospitals(db, staff=staff, refresh=False)
        hospital = db.scalar(select(Hospital).where(Hospital.registration_number == DEMO_HOSPITAL))
        assert hospital is not None

        admin, new = _account(db, "admin", password_hash, hospital_id=hospital.id)
        if new:
            created.append("hospital admin")
        second = db.scalar(select(Hospital).where(Hospital.registration_number == SECOND_HOSPITAL))
        if second is not None:
            _, new = _account(db, "admin2", password_hash, hospital_id=second.id)
            if new:
                created.append("second hospital admin")
        patient_user, new = _account(db, "patient", password_hash)
        if new:
            db.add(Patient(user_id=patient_user.id, city="Pune", state="Maharashtra"))
            created.append("patient")
        operator_user, new = _account(db, "operator", password_hash)
        operator = db.scalar(
            select(AmbulanceOperator).where(AmbulanceOperator.user_id == operator_user.id)
        )
        if operator is None:
            operator = AmbulanceOperator(user_id=operator_user.id, hospital_id=hospital.id)
            db.add(operator)
            db.flush()
            created.append("ambulance operator")

        fleet = [
            ("SYN-AMB-001", "MH12 SY 0001", AmbulanceType.ALS, operator.id,
             [AmbulanceCapability.OXYGEN, AmbulanceCapability.STRETCHER,
              AmbulanceCapability.CARDIAC_MONITOR, AmbulanceCapability.DEFIBRILLATOR], (18.545, 73.861)),
            ("SYN-AMB-002", "MH12 SY 0002", AmbulanceType.BLS, None,
             [AmbulanceCapability.BASIC_FIRST_AID, AmbulanceCapability.STRETCHER], (18.540, 73.866)),
        ]  # fmt: skip
        for number, registration, kind, crew, capabilities, (lat, lon) in fleet:
            if db.scalar(select(Ambulance).where(Ambulance.ambulance_number == number)) is None:
                db.add(
                    Ambulance(
                        hospital_id=hospital.id,
                        ambulance_number=number,
                        vehicle_registration_number=registration,
                        ambulance_type=kind,
                        capabilities=capabilities,
                        current_operator_id=crew,
                        base_location=point(lat, lon),
                        is_simulated=True,
                    )
                )
                created.append(f"ambulance {number}")
        db.commit()

        # One request waiting for the demo hospital's review (through the normal service,
        # so status history and events are exactly what the application records).
        patient = db.scalar(select(Patient).where(Patient.user_id == patient_user.id))
        assert patient is not None
        active = db.scalar(
            select(EmergencyRequest.id).where(
                EmergencyRequest.patient_id == patient.id,
                EmergencyRequest.status.in_(ACTIVE_STATUSES),
            )
        )
        if active is None:
            request, _ = create_request(
                db,
                patient_user,
                EmergencyRequestCreate(
                    request_type=EmergencyRequestType.ICU_REQUIREMENT,
                    priority=EmergencyPriority.HIGH,
                    required_resources=[ResourceCategory.ICU_BEDS, ResourceCategory.OXYGEN_SUPPORT],
                    location=GeoPointIn(latitude=18.531, longitude=73.847),
                    location_address="Synthetic demo address, Shivajinagar, Pune",
                    contact_phone="+91 90000 00001",
                    hospital_id=hospital.id,
                    share_medical_info=False,
                ),
                idempotency_key=None,
            )
            created.append(f"emergency request {request.request_number}")

        # Part 10: synthetic "discovered" hospitals (as if found in public map data), so the
        # nearby-hospitals page shows both categories without calling the real provider.
        # One of them is the map record of the demo partner (linked: listed once).
        for external_id, name, km_north, km_east, emergency, linked in DISCOVERED:
            if db.scalar(
                select(DiscoveredHospital.id).where(
                    DiscoveredHospital.source == DiscoverySource.SYNTHETIC,
                    DiscoveredHospital.external_id == external_id,
                )
            ):
                continue
            lat = CENTRE[0] + km_north * KM_LAT
            lon = CENTRE[1] + km_east * KM_LON
            if linked:  # exactly at the partner's location, same name
                lat, lon = hospital.latitude, hospital.longitude
            db.add(
                DiscoveredHospital(
                    source=DiscoverySource.SYNTHETIC,
                    external_id=external_id,
                    name=name,
                    normalized_name=normalize_name(name),
                    location=point(lat, lon),
                    city="Pune",
                    state="Maharashtra",
                    country="India",
                    facility_type="hospital",
                    emergency=emergency,
                    specialties=[],
                    external_metadata={"note": "synthetic demo record"},
                    data_quality=55 if emergency else 40,
                    is_simulated=True,
                    link_status=DiscoveryLinkStatus.LINKED
                    if linked
                    else DiscoveryLinkStatus.UNLINKED,
                    linked_hospital_id=hospital.id if linked else None,
                    link_method="automatic" if linked else None,
                    linked_at=datetime.now(UTC) if linked else None,
                )
            )
            created.append(f"discovered hospital {external_id}")
        db.commit()

    print(
        f"Synthetic hospitals: {counts[0]} created, {counts[2]} approved. "
        f"Demo records created: {', '.join(created) or 'none (already present)'}."
    )
    print("Demo accounts (see docs/DEMO_SETUP.md): " + ", ".join(a[0] for a in ACCOUNTS.values()))


if __name__ == "__main__":
    main()
