"""HealthGrid management commands, run on the server by authorized platform staff.

Privileged accounts are never created through public sign-up. These commands
are the controlled onboarding path until the later stages add in-app workflows.
Run from the ``backend`` directory with the virtual environment's Python:

    python -m app.cli create-verification-staff --email staff@hg.example --full-name "A. Rao"
    python -m app.cli invite-operator --email driver1@healthgrid.example --hospital REG-123
    python -m app.cli affiliate-operator --email driver1@healthgrid.example --hospital REG-123
    python -m app.cli suspend-operator --email driver1@healthgrid.example --reason "..."
    python -m app.cli reinstate-operator --email driver1@healthgrid.example
    python -m app.cli purge-locations [--older-than-days 30]
    python -m app.cli set-active --email someone@example.com --inactive
    python -m app.cli audit-log [--action auth.login_failed] [--actor USER_ID] [--limit 50]
    python -m app.cli matching-sensitivity

Passwords are prompted for (not echoed), or read from standard input with
``--password-stdin`` for scripts. They never appear in the command line or logs.
"""

import argparse
import getpass
import sys

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.fields import Email
from app.core.permissions import UserRole
from app.database.connection import SessionLocal
from app.database.models import AmbulanceOperator, Hospital, User
from app.modules.auth import service
from app.modules.auth.schemas import validate_password_strength

_email_adapter = TypeAdapter(Email)


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        password = sys.stdin.readline().rstrip("\r\n")
    else:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != password:
            raise SystemExit("Passwords do not match.")
    try:
        return validate_password_strength(password)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


def _validated_email(raw: str) -> str:
    try:
        return _email_adapter.validate_python(raw)
    except ValidationError as exc:
        raise SystemExit(f"Invalid email address: {raw!r}") from exc


def create_verification_staff(args: argparse.Namespace) -> None:
    email = _validated_email(args.email)
    password = _read_password(args.password_stdin)
    with SessionLocal() as db:
        user = service.create_verification_staff(
            db, email=email, full_name=args.full_name, password=password
        )
    print(f"Created verification staff account {user.email} (id {user.id}).")


def _hospital_by_registration(db: Session, registration_number: str) -> Hospital:
    hospital = db.scalar(
        select(Hospital).where(Hospital.registration_number == registration_number.strip())
    )
    if hospital is None:
        raise SystemExit(f"Error: no hospital with registration number {registration_number!r}.")
    return hospital


def _operator_by_email(db: Session, email: str) -> AmbulanceOperator:
    from app.modules.ambulances.fleet import operator_profile

    user = db.scalar(select(User).where(User.email == email))
    if user is None or user.role is not UserRole.AMBULANCE_OPERATOR:
        raise SystemExit(f"Error: {email} is not an ambulance operator account.")
    return operator_profile(db, user, for_update=True)


def invite_operator(args: argparse.Namespace) -> None:
    email = _validated_email(args.email)
    with SessionLocal() as db:
        hospital = _hospital_by_registration(db, args.hospital) if args.hospital else None
        issued = service.create_operator_invitation(
            db, email=email, invited_by="cli", hospital_id=hospital.id if hospital else None
        )
    if hospital is not None:
        print(f"The operator will join the ambulance fleet of {hospital.name}.")
    url = f"{get_settings().frontend_url}/register/operator#invite={issued.token}"
    hours = issued.expires_in_seconds // 3600
    print(f"Invitation for {email} (single use, valid for {hours} hours).")
    print("Send this link to the operator through a trusted channel:")
    print(url)


def affiliate_operator(args: argparse.Namespace) -> None:
    email = _validated_email(args.email)
    with SessionLocal() as db:
        operator = _operator_by_email(db, email)
        if operator.status.value in ("assigned", "on_trip"):
            raise SystemExit("Error: the operator is on an active assignment.")
        hospital = _hospital_by_registration(db, args.hospital)
        if operator.hospital_id != hospital.id:
            from app.database.models import Ambulance

            crewed = db.scalar(
                select(Ambulance).where(Ambulance.current_operator_id == operator.id)
            )
            if crewed is not None:
                crewed.current_operator_id = None
            operator.hospital_id = hospital.id
        db.commit()
    print(f"{email} now belongs to the ambulance fleet of {hospital.name}.")


def suspend_operator(args: argparse.Namespace) -> None:
    from app.modules.ambulances import fleet

    email = _validated_email(args.email)
    with SessionLocal() as db:
        fleet.suspend(db, _operator_by_email(db, email), args.reason)
        db.commit()
    print(f"{email} is suspended from ambulance assignments.")


def reinstate_operator(args: argparse.Namespace) -> None:
    from app.modules.ambulances import fleet

    email = _validated_email(args.email)
    with SessionLocal() as db:
        fleet.reinstate(_operator_by_email(db, email))
        db.commit()
    print(f"{email} is reinstated (off duty until they go on duty).")


def purge_locations(args: argparse.Namespace) -> None:
    from app.modules.ambulances.tracking import purge_location_history

    with SessionLocal() as db:
        removed = purge_location_history(db, older_than_days=args.older_than_days)
    print(f"Deleted {removed} stored ambulance location points.")


def set_active(args: argparse.Namespace) -> None:
    email = _validated_email(args.email)
    with SessionLocal() as db:
        user = service.set_user_active(db, email=email, active=not args.inactive)
    state = "active" if user.is_active else "inactive (all sessions signed out)"
    print(f"{user.email} is now {state}.")


def audit_log(args: argparse.Namespace) -> None:
    """Unscoped audit read for platform operators with server access (includes account
    and session events, which the web API never returns)."""
    import json
    import uuid

    from app.modules.audit.service import cli_rows

    actor = uuid.UUID(args.actor) if args.actor else None
    with SessionLocal() as db:
        rows = cli_rows(db, action=args.action, actor_user_id=actor, limit=args.limit)
        for row in rows:
            print(
                json.dumps(
                    {
                        "id": row.id,
                        "created_at": row.created_at.isoformat(),
                        "action": row.action,
                        "outcome": row.outcome,
                        "actor_user_id": str(row.actor_user_id) if row.actor_user_id else None,
                        "actor_role": row.actor_role.value if row.actor_role else None,
                        "resource": f"{row.resource_type}:{row.resource_id}",
                        "hospital_ids": [str(h) for h in row.hospital_ids],
                        "request_id": row.request_id,
                        "ip_address": str(row.ip_address) if row.ip_address else None,
                        "description": row.description,
                        "metadata": row.details,
                    }
                )
            )


def matching_sensitivity(args: argparse.Namespace) -> None:
    from app.modules.matching import sensitivity

    print(sensitivity.format_report(sensitivity.run()))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    staff = commands.add_parser(
        "create-verification-staff", help="Create a verification staff account."
    )
    staff.add_argument("--email", required=True)
    staff.add_argument("--full-name", required=True)
    staff.add_argument(
        "--password-stdin", action="store_true", help="Read the password from stdin."
    )
    staff.set_defaults(handler=create_verification_staff)

    invite = commands.add_parser(
        "invite-operator", help="Create a single-use operator invitation link."
    )
    invite.add_argument("--email", required=True)
    invite.add_argument("--hospital", help="Registration number of the operator's hospital.")
    invite.set_defaults(handler=invite_operator)

    affiliate = commands.add_parser(
        "affiliate-operator", help="Attach an operator to a hospital's ambulance fleet."
    )
    affiliate.add_argument("--email", required=True)
    affiliate.add_argument("--hospital", required=True, help="Hospital registration number.")
    affiliate.set_defaults(handler=affiliate_operator)

    suspend = commands.add_parser("suspend-operator", help="Suspend an operator.")
    suspend.add_argument("--email", required=True)
    suspend.add_argument("--reason", required=True)
    suspend.set_defaults(handler=suspend_operator)

    reinstate = commands.add_parser("reinstate-operator", help="Lift an operator's suspension.")
    reinstate.add_argument("--email", required=True)
    reinstate.set_defaults(handler=reinstate_operator)

    purge = commands.add_parser(
        "purge-locations", help="Delete stored ambulance GPS points past the retention period."
    )
    purge.add_argument("--older-than-days", type=int, default=None)
    purge.set_defaults(handler=purge_locations)

    active = commands.add_parser("set-active", help="Activate or deactivate an account.")
    active.add_argument("--email", required=True)
    active.add_argument("--inactive", action="store_true", help="Deactivate instead of activate.")
    active.set_defaults(handler=set_active)

    audit_cmd = commands.add_parser("audit-log", help="Print recent audit events (newest first).")
    audit_cmd.add_argument("--action", default=None)
    audit_cmd.add_argument("--actor", default=None, help="Actor user id.")
    audit_cmd.add_argument("--limit", type=int, default=50)
    audit_cmd.set_defaults(handler=audit_log)

    sensitivity_cmd = commands.add_parser(
        "matching-sensitivity", help="Run the synthetic matching weight analysis."
    )
    sensitivity_cmd.set_defaults(handler=matching_sensitivity)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        args.handler(args)
    except AppError as exc:
        raise SystemExit(f"Error: {exc.message}") from exc


if __name__ == "__main__":
    main()
