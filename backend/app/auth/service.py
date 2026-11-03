from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import verify_password
from app.core.models import UserModel


# A valid scrypt hash for a password nobody uses. Verifying against it for
# unknown or inactive accounts keeps failed logins computationally comparable,
# so response timing does not reveal whether an email is registered.
_DUMMY_PASSWORD_HASH = (
    "scrypt$16384$8$1$bXcSvSFKTM7RRT7zFq8SOw==$"
    "pnudTWa4NaYs4DWvyMi/aicZodHqF/Ts0Aj2vtFcf/Wfxzl4a8kR5wJhFh25eCOhlktVGoLel60YZzqrxg0UJw=="
)


def authenticate_user(session: Session, email: str, password: str) -> UserModel | None:
    user = session.scalar(select(UserModel).where(UserModel.email == email.lower()))
    password_hash = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    password_matches = verify_password(password, password_hash)
    if user is None or not user.is_active or not password_matches:
        return None
    return user


# The seed routine creates this exact account. A demo session never guesses a
# credential: it can only resolve this fixed, seeded operator identity. The
# route is also limited to local development/test and a loopback client.
SEEDED_DEMO_OPERATOR_EMAIL = "operator@demo.resqnet.local"


def seeded_demo_operator(session: Session) -> UserModel | None:
    """Return the active seeded rescue operator, or ``None`` when absent.

    Deliberately narrower than an email lookup: the account must have the
    expected role and must belong to the seeded demo organization. This keeps
    the local demo session from ever selecting a real operational account,
    even if a deployment reuses the demo email for another purpose.
    """

    from app.incidents.seed import DEMO_ORGANIZATION_ID

    user = session.scalar(
        select(UserModel).where(UserModel.email == SEEDED_DEMO_OPERATOR_EMAIL)
    )
    if (
        user is None
        or not user.is_active
        or user.role != "rescue_operator"
        or user.organization_id != DEMO_ORGANIZATION_ID
    ):
        return None
    return user

