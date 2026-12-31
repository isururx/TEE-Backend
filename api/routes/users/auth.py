from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResendOtpRequest,
    ResetPasswordRequest,
    Verify2FARequest,
    VerifyRegistrationOtpRequest,
    VerifyResetOtpRequest,
)
from app.services import auth_service
from app.services.auth_service import (
    challenge_store,
    otp_lockout_store,
    otp_store,
    password_reset_tokens,
    registration_otp_store,
    reset_otp_store,
)

router = APIRouter()
_optional_bearer = HTTPBearer(auto_error=False)

__all__ = [
    "router",
    "otp_store",
    "otp_lockout_store",
    "challenge_store",
    "reset_otp_store",
    "password_reset_tokens",
    "registration_otp_store",
]


@router.post("/verify-2fa")
async def verify_2fa(data: Verify2FARequest, db: Session = Depends(get_db)):
    return auth_service.verify_2fa(db, data)


@router.post("/login")
async def login(
    data: LoginRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return auth_service.login_user(db, data, background_tasks)


@router.post("/register")
async def register(
    data: RegisterRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return auth_service.register_user(db, data, background_tasks)


@router.post("/resend-registration-otp")
async def resend_registration_otp(
    data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
):
    return auth_service.resend_registration_otp(data, background_tasks)


@router.post("/verify-registration-otp", status_code=201)
async def verify_registration_otp(
    data: VerifyRegistrationOtpRequest,
    db: Session = Depends(get_db),
):
    return auth_service.verify_registration_otp(db, data)


@router.post("/resend-otp")
async def resend_otp(
    data: ResendOtpRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return await auth_service.resend_2fa_otp(db, data, background_tasks)


@router.get("/me")
async def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "user_id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "role": current_user.role,
        "status": current_user.status,
        "profile_image": getattr(current_user, "profile_image", None),
    }


@router.post("/logout")
async def logout(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_optional_bearer),
    db: Session = Depends(get_db),
):
    token = credentials.credentials if credentials and credentials.credentials else None
    return auth_service.logout_user(db, token)


@router.post("/forgot-password")
async def forgot_password(
    data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    return auth_service.request_password_reset(db, data, background_tasks)


@router.post("/verify-reset-otp")
async def verify_reset_otp(data: VerifyResetOtpRequest):
    return auth_service.verify_password_reset_otp(data)


@router.post("/reset-password")
async def reset_password(data: ResetPasswordRequest, db: Session = Depends(get_db)):
    return auth_service.perform_password_reset(db, data)
