from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.security import read_token
from app.core.database import Database
from app.core.models import UserModel


bearer_scheme = HTTPBearer(auto_error=False)


def get_session(request: Request):
    database: Database = request.app.state.database
    with database.session() as session:
        yield session


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_session),
) -> UserModel:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication is required.")
    user_id = read_token(credentials.credentials, request.app.state.settings.token_secret)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token.")
    user = session.get(UserModel, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication is required.")
    return user


def get_current_user_optional(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_session),
) -> UserModel | None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    user_id = read_token(credentials.credentials, request.app.state.settings.token_secret)
    if user_id is None:
        return None
    user = session.get(UserModel, user_id)
    if user is None or not user.is_active:
        return None
    return user


def require_roles(*roles: str) -> Callable:
    def dependency(user: UserModel = Depends(get_current_user)) -> UserModel:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient role permission.")
        return user
    return dependency

