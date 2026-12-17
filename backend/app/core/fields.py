"""Reusable, validated Pydantic field types shared by several modules."""

from typing import Annotated

from pydantic import AfterValidator, EmailStr, StringConstraints


def _normalize_email(email: str) -> str:
    return email.strip().lower()


# Validated e-mail, stored lower-case (the column is also case-insensitive CITEXT).
Email = Annotated[EmailStr, AfterValidator(_normalize_email)]

FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]

# Digits with optional leading "+", spaces, brackets and dashes, e.g. "+91 98765 43210".
Phone = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=7, max_length=32, pattern=r"^\+?[0-9 ()-]+$"
    ),
]
