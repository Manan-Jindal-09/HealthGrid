"""Profile update schema.

This is an *allowlist*: only ``full_name`` and ``phone`` can be changed here.
``extra="forbid"`` turns any other field (role, hospital_id, is_active,
is_email_verified, email...) into a 422 error, so a user can never raise their
own privileges or claim a hospital through this endpoint.
"""

from pydantic import BaseModel, ConfigDict, model_validator

from app.core.fields import FullName, Phone


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: FullName | None = None
    phone: Phone | None = None  # send null to remove the phone number

    @model_validator(mode="after")
    def _full_name_cannot_be_removed(self) -> "ProfileUpdateRequest":
        if "full_name" in self.model_fields_set and self.full_name is None:
            raise ValueError("full_name cannot be empty.")
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self
