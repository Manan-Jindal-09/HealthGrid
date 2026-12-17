"""HealthGrid management commands, run on the server by authorized platform staff.

Privileged accounts are never created through public sign-up. These commands
are the controlled onboarding path until the later stages add in-app workflows.
Run from the ``backend`` directory with the virtual environment's Python:

    python -m app.cli create-verification-staff --email staff@hg.example --full-name "A. Rao"
    python -m app.cli invite-operator --email driver1@healthgrid.example
    python -m app.cli set-active --email someone@example.com --inactive

Passwords are prompted for (not echoed), or read from standard input with
``--password-stdin`` for scripts. They never appear in the command line or logs.
"""

import argparse
import getpass
import sys

from pydantic import TypeAdapter, ValidationError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.fields import Email
from app.database.connection import SessionLocal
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


def invite_operator(args: argparse.Namespace) -> None:
    email = _validated_email(args.email)
    with SessionLocal() as db:
        issued = service.create_operator_invitation(db, email=email, invited_by="cli")
    url = f"{get_settings().frontend_url}/register/operator#invite={issued.token}"
    hours = issued.expires_in_seconds // 3600
    print(f"Invitation for {email} (single use, valid for {hours} hours).")
    print("Send this link to the operator through a trusted channel:")
    print(url)


def set_active(args: argparse.Namespace) -> None:
    email = _validated_email(args.email)
    with SessionLocal() as db:
        user = service.set_user_active(db, email=email, active=not args.inactive)
    state = "active" if user.is_active else "inactive (all sessions signed out)"
    print(f"{user.email} is now {state}.")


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
    invite.set_defaults(handler=invite_operator)

    active = commands.add_parser("set-active", help="Activate or deactivate an account.")
    active.add_argument("--email", required=True)
    active.add_argument("--inactive", action="store_true", help="Deactivate instead of activate.")
    active.set_defaults(handler=set_active)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        args.handler(args)
    except AppError as exc:
        raise SystemExit(f"Error: {exc.message}") from exc


if __name__ == "__main__":
    main()
