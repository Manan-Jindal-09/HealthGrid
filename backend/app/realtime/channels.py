"""Logical channel names. Clients never name Redis channels: these strings are
matched against a fixed grammar and authorised on the server (see ``authorization``)."""

import re
import uuid

PUBLIC_RESOURCES = "public:resources"
VERIFICATION = "verification"

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
PATTERN = re.compile(
    rf"^(user|hospital|request|assignment|public:hospital):({_UUID})$"
    r"|^(public:resources|verification)$"
)


def user(user_id: uuid.UUID) -> str:
    return f"user:{user_id}"


def hospital(hospital_id: uuid.UUID) -> str:
    """Private channel of one hospital (its administrators only)."""
    return f"hospital:{hospital_id}"


def public_hospital(hospital_id: uuid.UUID) -> str:
    """Public resource updates of one approved hospital (anyone signed in)."""
    return f"public:hospital:{hospital_id}"


def request(request_id: uuid.UUID) -> str:
    return f"request:{request_id}"


def assignment(assignment_id: uuid.UUID) -> str:
    """One ambulance trip: its patient, its hospital's admins and its operator."""
    return f"assignment:{assignment_id}"


def parse(channel: str) -> tuple[str, uuid.UUID | None] | None:
    """("request", id) / ("public:resources", None), or None if not a valid name."""
    match = PATTERN.match(channel.strip().lower())
    if match is None:
        return None
    if match.group(3):
        return match.group(3), None
    return match.group(1), uuid.UUID(match.group(2))
