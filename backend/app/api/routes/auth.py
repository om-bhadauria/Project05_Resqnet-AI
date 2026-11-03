from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.schemas import ResponseMeta
from app.auth.schemas import AuthenticatedUserResponse, LoginRequest, TokenResponse
from app.auth.security import issue_token
from app.auth.service import authenticate_user, seeded_demo_operator


router = APIRouter(prefix="/auth", tags=["authentication"])

# Uvicorn/TestClient loopback peers only. A proxied or remote client is never
# treated as local, so this route cannot be used to obtain a token remotely.
_LOCAL_DEMO_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


def _token_response(user, request: Request) -> TokenResponse:
    settings = request.app.state.settings
    return TokenResponse(
        access_token=issue_token(user.id, settings.token_secret, settings.token_ttl_minutes),
        expires_in=settings.token_ttl_minutes * 60,
        user=AuthenticatedUserResponse(
            id=user.id,
            organization_id=user.organization_id,
            email=user.email,
            role=user.role,
        ),
    )


@router.post("/login", response_model=dict)
def login(payload: LoginRequest, request: Request, session: Session = Depends(get_session)) -> dict:
    user = authenticate_user(session, payload.email, payload.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    return {
        "data": _token_response(user, request),
        "meta": ResponseMeta(request_id=request.state.request_id),
    }


@router.post("/demo-session", response_model=dict)
def demo_session(request: Request, session: Session = Depends(get_session)) -> dict:
    """Issue a normal local token for the seeded demo operator.

    This is a development/test convenience for the Rescue Command Center demo.
    It is not an authorization bypass: the caller still receives the same
    scoped token as a password login, and every downstream route continues to
    enforce role and organization checks. The route fails closed unless demo
    seeding is enabled, the environment is development/test, the explicit
    demo-auto-login flag is on, and the client is loopback.
    """

    settings = request.app.state.settings
    client_host = request.client.host if request.client else ""
    enabled = (
        settings.demo_auto_login
        and settings.seed_demo_data
        and settings.environment in {"development", "test"}
        and client_host in _LOCAL_DEMO_HOSTS
    )
    if not enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local demo sessions are disabled for this server or client.",
        )
    user = seeded_demo_operator(session)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The seeded demo operator account is not available.",
        )
    return {
        "data": {
            **_token_response(user, request).model_dump(),
            "demo_session": True,
        },
        "meta": ResponseMeta(request_id=request.state.request_id),
    }

