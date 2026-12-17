"""Patient profile: one row per patient user, created automatically at registration."""

import uuid
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING

from geoalchemy2 import Geography, WKBElement
from sqlalchemy import Date, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_values

if TYPE_CHECKING:
    from app.database.models.user import User


class PatientSex(StrEnum):
    FEMALE = "female"
    MALE = "male"
    INTERSEX = "intersex"
    UNKNOWN = "unknown"


class BloodGroup(StrEnum):
    A_POSITIVE = "A+"
    A_NEGATIVE = "A-"
    B_POSITIVE = "B+"
    B_NEGATIVE = "B-"
    AB_POSITIVE = "AB+"
    AB_NEGATIVE = "AB-"
    O_POSITIVE = "O+"
    O_NEGATIVE = "O-"


class Patient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "patients"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    # All profile details are optional (Stage 4 patient portal).
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    sex: Mapped[PatientSex | None] = mapped_column(
        Enum(PatientSex, name="patient_sex", values_callable=enum_values)
    )
    blood_group: Mapped[BloodGroup | None] = mapped_column(
        Enum(BloodGroup, name="blood_group", values_callable=enum_values)
    )
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(32))
    # Stage 4: home address (optional) and medical information the patient chooses to
    # record (allergies, conditions, medication). Never public; shared with a hospital
    # only when the patient ticks "share" on an emergency request (as a snapshot).
    address_line: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(16))
    medical_notes: Mapped[str | None] = mapped_column(Text)
    # geography(Point, 4326): longitude/latitude on the WGS84 sphere; distances in metres.
    default_location: Mapped[WKBElement | None] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=True)
    )

    user: Mapped["User"] = relationship(back_populates="patient")

    def __repr__(self) -> str:
        return f"<Patient id={self.id} user_id={self.user_id}>"
