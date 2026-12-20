"""User accounts for every role."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.permissions import UserRole
from app.database.base import Base
from app.database.mixins import TimestampMixin, UUIDPrimaryKeyMixin, enum_values

if TYPE_CHECKING:
    from app.database.models.patient import Patient


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    # CITEXT = case-insensitive text: "A@x.com" and "a@x.com" are the same email.
    email: Mapped[str] = mapped_column(CITEXT(), nullable=False, unique=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    # Argon2id hash string ("$argon2id$v=19$m=65536,t=3,p=4$...") - never the password.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", values_callable=enum_values), nullable=False
    )
    # Hospital this admin manages (Stage 3, migration 0003). The hospital and its
    # first admin are created in one transaction. ``use_alter``: users and
    # hospitals reference each other (hospitals.verified_by), so this foreign key
    # is created after both tables exist.
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("hospitals.id", use_alter=True), index=True
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    is_email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Incremented on password change/reset or deactivation. Every access and refresh
    # token carries the version it was issued with; a mismatch rejects the token at
    # once, so old tokens die immediately instead of after their expiry.
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    terms_accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    patient: Mapped["Patient | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    __table_args__ = (
        # A hospital_admin MUST belong to a hospital; every other role MUST NOT.
        CheckConstraint(
            "(role = 'hospital_admin') = (hospital_id IS NOT NULL)",
            name="hospital_admin_requires_hospital",
        ),
        CheckConstraint("token_version >= 0", name="token_version_non_negative"),
    )

    def __repr__(self) -> str:  # never include the email or hash in logs
        return f"<User id={self.id} role={self.role}>"
