"""Create one organization-scoped operator account without demo seeding.

Passwords are read from a prompt or stdin and are never accepted as command
arguments, echoed, or written to logs. The command refuses to create a second
account for an existing email instead of silently changing its password.
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys

from sqlalchemy import select

from app.auth.security import hash_password
from app.core.config import Settings
from app.core.database import Database, TransactionCommitError, commit_or_raise
from app.core.models import OrganizationModel, UserModel


ALLOWED_ROLES = ("verifier", "rescue_operator")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 12


def _read_password() -> str:
    if sys.stdin.isatty():
        first = getpass.getpass("Password: ")
        second = getpass.getpass("Confirm password: ")
        if first != second:
            raise SystemExit("Passwords do not match.")
        return first
    return sys.stdin.readline().rstrip("\n")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Provision one organization and operator account in the configured "
            "database. The password is read from a prompt or stdin."
        )
    )
    parser.add_argument("--email", required=True)
    parser.add_argument("--organization", required=True)
    parser.add_argument("--role", required=True, choices=ALLOWED_ROLES)
    parser.add_argument(
        "--allow-development",
        action="store_true",
        help="Permit running against a non-production RESQNET_ENV.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    settings = Settings.from_environment()
    if not settings.is_production and not args.allow_development:
        print(
            "Refusing to provision outside production without --allow-development.",
            file=sys.stderr,
        )
        return 2

    email = args.email.strip().lower()
    organization_name = args.organization.strip()
    if not EMAIL_PATTERN.match(email) or len(email) > 320:
        print("The email address is not valid.", file=sys.stderr)
        return 2
    if not organization_name or len(organization_name) > 200:
        print("The organization name must be 1-200 characters.", file=sys.stderr)
        return 2

    password = _read_password()
    if len(password) < MIN_PASSWORD_LENGTH:
        print(
            f"The password must be at least {MIN_PASSWORD_LENGTH} characters.",
            file=sys.stderr,
        )
        return 2

    database = Database(settings.database_url)
    try:
        with database.transaction() as session:
            existing = session.scalar(
                select(UserModel).where(UserModel.email == email)
            )
            if existing is not None:
                print(
                    "An account with this email already exists; nothing was changed.",
                    file=sys.stderr,
                )
                return 3

            organization = session.scalar(
                select(OrganizationModel).where(
                    OrganizationModel.name == organization_name
                )
            )
            if organization is None:
                organization = OrganizationModel(
                    name=organization_name,
                    is_demo=False,
                )
                session.add(organization)
                session.flush()
            elif organization.is_demo:
                print(
                    "The organization name belongs to the demo organization; "
                    "choose a different organization name.",
                    file=sys.stderr,
                )
                return 3

            user = UserModel(
                organization_id=organization.id,
                email=email,
                password_hash=hash_password(password),
                role=args.role,
                is_active=True,
            )
            session.add(user)
            commit_or_raise(session)
            print(
                f"Created {user.role} account {user.email} in organization "
                f"{organization.name} (user id {user.id})."
            )
    except TransactionCommitError:
        print(
            "The account could not be committed. No partial account was kept.",
            file=sys.stderr,
        )
        return 4
    finally:
        database.engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
