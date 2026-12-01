from typing import Iterable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from sqlalchemy.orm import Session
from app.core.security import SECRET_KEY, ALGORITHM
from app.db.database import get_db
from app.db.models.revoked_token import RevokedToken
from app.db.models.user import User

security = HTTPBearer(auto_error=False)

ADMIN_ROLES = frozenset({"admin"})
MANAGEMENT_ROLES = frozenset({"admin", "manager", "estate manager"})
OPERATIONS_ROLES = frozenset({"admin", "manager", "estate manager", "supervisor"})
ALL_STAFF_ROLES = frozenset({"admin", "manager", "estate manager", "supervisor", "worker", "field worker"})


def normalize_role(role: str | None) -> str:
    """Normalize a user role string for consistent authorization checks."""
    normalized = (role or "").strip().strip("'\"").strip().lower()
    if normalized in {"administrator", "system admin", "super admin", "system administrator"}:
        return "admin"
    return normalized


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user_id_int = int(user_id)
    except (JWTError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if db.query(RevokedToken).filter(RevokedToken.token == token).first():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked. Please log in again."
        )

    user = db.query(User).filter(User.id == user_id_int).first()

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_status = (getattr(user, "status", "active") or "").strip().lower()
    if user_status != "active":
        detail = {
            "pending": "Your account is pending administrator approval.",
            "hold": "Your account is temporarily on hold. Contact an administrator.",
            "deactivated": "Your account has been permanently deactivated.",
        }.get(user_status, "User account is inactive")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )

    return user


def require_roles(allowed_roles: Iterable[str]):
    """Build a FastAPI dependency that enforces membership in allowed_roles."""
    normalized_allowed = frozenset(normalize_role(role) for role in allowed_roles)

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if normalize_role(current_user.role) not in normalized_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action"
            )
        return current_user

    return _dependency


def require_self_or_roles(
    target_user_id: int,
    current_user: User,
    allowed_roles: Iterable[str],
) -> None:
    """Allow access only to the resource owner or an authorized role."""
    if current_user.id == target_user_id:
        return
    normalized_allowed = frozenset(normalize_role(role) for role in allowed_roles)
    if normalize_role(current_user.role) not in normalized_allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this resource"
        )
