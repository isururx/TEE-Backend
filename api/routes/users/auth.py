import os
import re
from datetime import datetime, timedelta
from secrets import randbelow, token_urlsafe
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.dependencies.auth import get_current_user, normalize_role
from app.core.password import hash_password, needs_rehash, verify_password
from app.core.validators import (
    validate_address,
    validate_dob,
    validate_email_format,
    validate_person_name,
    validate_phone,
    validate_username,
)
from app.core.security import ALGORITHM, SECRET_KEY, create_access_token
from app.db.database import get_db
from app.db.models.activity_log import ActivityLog
from app.db.models.revoked_token import RevokedToken
from app.db.models.user import User
from app.db.models.worker import Worker
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    VerifyRegistrationOtpRequest,
    VerifyResetOtpRequest,
)
from app.services.email_service import send_otp_email
from app.services.sms_service import send_sms
from app.services.worker_service import _sync_sequence


router = APIRouter()

# Temporary in-memory stores. For multi-instance deployments, move these to Redis.
otp_store = {}
otp_lockout_store = {}
challenge_store = {}
reset_otp_store = {}
password_reset_tokens = {}
registration_otp_store = {}

RESET_OTP_EXPIRY_MINUTES = 5
RESET_TOKEN_EXPIRY_MINUTES = 10
RESET_OTP_MAX_ATTEMPTS = 5
RESET_OTP_RESEND_SECONDS = 60
OTP_BASE_LOCKOUT_SECONDS = 60
OTP_MAX_LOCKOUT_SECONDS = 1800


def _check_otp_lockout(user_id: int) -> None:
    """Raise 429 with Retry-After if the user is in an active OTP lockout window."""
    entry = otp_lockout_store.get(user_id)
    if not entry:
        return
    locked_until = entry.get("locked_until")
    now = datetime.utcnow()
    if locked_until and now < locked_until:
        remaining = max(1, int((locked_until - now).total_seconds()))
        raise HTTPException(
            status_code=429,
            detail=f"Too many incorrect OTP attempts. Please wait {remaining} seconds before trying again.",
            headers={"Retry-After": str(remaining)},
        )

# Existing password-reset flow retained for compatibility. It should also be
# moved to persistent storage before horizontal scaling.
reset_otp_store = {}
password_reset_tokens = {}


class Verify2FARequest(BaseModel):
    user_id: Optional[int] = None
    challenge_id: Optional[str] = None
    otp: str


class ResendOtpRequest(BaseModel):
    user_id: Optional[int] = None
    challenge_id: Optional[str] = None
    method: str = "email"


def _resolve_challenge_user_id(user_id: Optional[int], challenge_id: Optional[str]) -> int:
    if challenge_id:
        resolved = challenge_store.get(challenge_id)
        if resolved is None:
            raise HTTPException(
                status_code=401,
                detail="Your verification request has expired. Please log in again.",
            )
        return resolved
    if user_id is not None:
        return user_id
    raise HTTPException(status_code=400, detail="user_id or challenge_id is required")


def _mask_email(email: str) -> str:
    if not email or "@" not in email:
        return "your registered email"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f"{prefix}***@{domain}"


def _mask_phone(phone: str | None) -> str:
    if not phone:
        return "Not set"
    cleaned = phone.strip()
    return f"{cleaned[:3]} *** {cleaned[-4:]}" if len(cleaned) > 4 else cleaned


def _debug_otp_enabled() -> bool:
    return os.getenv("OTP_DEBUG_LOG", "false").strip().lower() in {"1", "true", "yes", "on"}


def _send_otp_email_bg(recipient_email: str, otp: str, purpose: str = "2FA") -> None:
    """Password-reset compatibility sender. Never prints codes unless debug is enabled."""
    if _debug_otp_enabled():
        print(f"[TEE OTP DEBUG] {purpose} code for {recipient_email}: {otp}", flush=True)
    try:
        send_otp_email(recipient_email=recipient_email, otp=otp, purpose=purpose)
    except Exception as exc:
        print(f"Background email delivery failed ({type(exc).__name__}).", flush=True)


@router.post("/verify-2fa")
async def verify_2fa(data: Verify2FARequest, db: Session = Depends(get_db)):
    target_user_id = _resolve_challenge_user_id(data.user_id, data.challenge_id)
    user = db.query(User).filter(User.id == target_user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    _check_otp_lockout(user.id)

    _check_otp_lockout(user.id)

    stored_otp = otp_store.get(user.id)
    if not stored_otp:
        raise HTTPException(status_code=401, detail="No active verification code")

    if datetime.utcnow() > stored_otp["expires_at"]:
        otp_store.pop(user.id, None)
        if data.challenge_id:
            challenge_store.pop(data.challenge_id, None)
        raise HTTPException(status_code=401, detail="Verification code has expired")

    if data.otp != stored_otp["otp"]:
        attempts = stored_otp.get("attempts", 0) + 1
        stored_otp["attempts"] = attempts
        remaining_attempts = RESET_OTP_MAX_ATTEMPTS - attempts
        if remaining_attempts <= 0:
            otp_store.pop(user.id, None)
            if data.challenge_id:
                challenge_store.pop(data.challenge_id, None)
            prev_count = otp_lockout_store.get(user.id, {}).get("lockout_count", 0)
            lockout_count = prev_count + 1
            wait_seconds = min(OTP_MAX_LOCKOUT_SECONDS, OTP_BASE_LOCKOUT_SECONDS * (3 ** (lockout_count - 1)))
            otp_lockout_store[user.id] = {
                "lockout_count": lockout_count,
                "locked_until": datetime.utcnow() + timedelta(seconds=wait_seconds),
            }
            raise HTTPException(
                status_code=429,
                detail=f"Too many incorrect OTP attempts. Please wait {wait_seconds} seconds before trying again.",
                headers={"Retry-After": str(wait_seconds)},
            )
        if remaining_attempts == 1:
            raise HTTPException(
                status_code=401,
                detail="Invalid verification code. Warning: Only 1 attempt remaining before temporary lockout.",
            )
        raise HTTPException(
            status_code=401,
            detail=f"Invalid verification code. {remaining_attempts} attempts remaining.",
        )

    otp_store.pop(user.id, None)
    otp_lockout_store.pop(user.id, None)
    if data.challenge_id:
        challenge_store.pop(data.challenge_id, None)
    access_token = create_access_token(user_id=user.id, role=user.role)
    db.add(ActivityLog(user_id=user.id, action="Login", details=f"User {user.name} logged in successfully"))
    db.commit()

    role_norm = normalize_role(user.role)
    if role_norm in {"worker", "field worker"}:
        needs_profile_completion = db.query(Worker).filter(Worker.id == user.id).first() is None
    else:
        needs_profile_completion = not (user.phone_num or "").strip()

    return {
        "success": True,
        "message": "2FA verification successful",
        "access_token": access_token,
        "token_type": "bearer",
        "user_id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "status": user.status,
            "profile_image": getattr(user, "profile_image", None),
        },
        "needs_profile_completion": needs_profile_completion,
    }


@router.post("/login")
async def login(
    data: LoginRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    identifier = (data.username or "").strip()
    if not identifier:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    user = (
        db.query(User)
        .filter(
            or_(
                User.name == identifier,
                User.email.ilike(identifier),
            )
        )
        .first()
    )
    if not user:
        db.add(ActivityLog(user_id=None, action="Login Failed", details=f"Failed login attempt for unknown user: {data.username}"))
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid username or password")

    if not verify_password(data.password, user.password):
        db.add(ActivityLog(user_id=user.id, action="Login Attempt", details=f"Failed login attempt for {user.name}"))
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid username or password")

    user_status = (getattr(user, "status", "active") or "").strip().lower()
    if user_status != "active":
        detail = {
            "pending": "Your account is pending administrator approval. Please wait for an administrator to approve your account.",
            "hold": "Your account is temporarily on hold. Please contact an administrator.",
            "deactivated": "Your account has been permanently deactivated and can no longer access the system.",
        }.get(user_status, "Your account is not active.")
        raise HTTPException(status_code=403, detail=detail)

    # Upgrade legacy plain-text passwords (and outdated Argon2 hashes) on successful login.
    if needs_rehash(user.password):
        upgraded_hash = hash_password(data.password)
        user.password = upgraded_hash
        worker = db.query(Worker).filter(Worker.id == user.id).first()
        if worker:
            worker.password = upgraded_hash
        db.commit()

    _check_otp_lockout(user.id)

    otp = f"{randbelow(1000000):06d}"
    otp_store[user.id] = {
        "otp": otp,
        "expires_at": datetime.utcnow() + timedelta(minutes=5),
        "attempts": 0,
    }

    print(f"[TEE OTP] Login OTP (email) for user {user.name}: {otp}", flush=True)

    # 7. Send OTP through Text.lk
    # try:
    #
    #     sms_message = (
    #         f"TEE verification code: {otp}. "
    #         "This code will expire in 5 minutes."
    #     )
    #
    #     sms_response = await send_sms(
    #         recipient=user.phone_num,
    #         message=sms_message
    #     )
    #
    #     print("SMS response:", sms_response)
    #
    # except Exception as e:
    #
    #     # Remove OTP if SMS failed
    #     otp_store.pop(user.id, None)
    #
    #     print("SMS sending error:", repr(e))
    #
    #     raise HTTPException(
    #         status_code=500,
    #         detail="Unable to send verification code"
    #     )

    # Send OTP via Email in background if configured
    if user.email:
        background_tasks.add_task(_send_otp_email_bg, user.email, otp, "2FA")

    challenge_id = token_urlsafe(24)
    challenge_store[challenge_id] = user.id

    return {
        "success": True,
        "message": "Verification code sent",
        "requires_2fa": True,
        "challenge_id": challenge_id,
        "delivery_method": "email",
        "delivery_status": "sent" if user.email else "console",
        "user_id": user.id,
        "masked_email": _mask_email(user.email),
        "masked_phone": _mask_phone(user.phone_num),
    }


EMAIL_DOMAIN_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$")


def _nic_exists(db: Session, nic_digits: str) -> bool:
    """Return True if a user or worker already uses this 12-digit NIC."""
    if db.query(User).filter(User.nic == nic_digits).first():
        return True
    try:
        nic_int = int(nic_digits)
    except ValueError:
        return False
    return db.query(Worker).filter(Worker.NIC == nic_int).first() is not None


@router.post("/register")
async def register(
    data: RegisterRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    username = validate_username(data.username, "Username")
    email = validate_email_format(data.email)
    if data.first_name:
        validate_person_name(data.first_name, "First name", required=False)
    if data.last_name:
        validate_person_name(data.last_name, "Last name", required=False)
    if data.dob is not None:
        validate_dob(data.dob, required=False, min_age=16)
    if data.phone_num:
        validate_phone(data.phone_num, required=False)
    if data.address:
        validate_address(data.address, required=False)

    if db.query(User).filter(User.email.ilike(email)).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists")

    if db.query(User).filter(User.name == username).first():
        raise HTTPException(status_code=400, detail="This username is already taken")

    allowed_register_roles = {
        "worker": "Worker",
        "supervisor": "Supervisor",
        "manager": "Manager",
        "admin": "Admin",
    }
    raw_role = (data.role or "Worker").strip().lower()
    if raw_role not in allowed_register_roles:
        raise HTTPException(status_code=400, detail="Invalid role selected")
    selected_role = allowed_register_roles[raw_role]

    allowed_genders = {"male": "Male", "female": "Female"}
    raw_gender = (data.gender or "").strip().lower()
    if raw_gender and raw_gender not in allowed_genders:
        raise HTTPException(status_code=400, detail="Invalid gender selected")
    selected_gender = allowed_genders[raw_gender] if raw_gender else None

    password_hash = hash_password(data.password)
    phone_str = (data.phone_num or "").strip()
    nic_raw = (data.nic or "").strip()
    if not nic_raw or not nic_raw.isdigit() or len(nic_raw) != 12:
        raise HTTPException(
            status_code=400,
            detail="NIC must be exactly 12 digits with numbers only",
        )
    if _nic_exists(db, nic_raw):
        raise HTTPException(status_code=400, detail="An account with this NIC already exists")
    nic_digits = nic_raw

    if not phone_str or not phone_str.isdigit() or len(phone_str) != 10:
        raise HTTPException(
            status_code=400,
            detail="Phone number must be exactly 10 digits",
        )
    phone_digits = phone_str
    first_name = (data.first_name or "").strip() or None
    last_name = (data.last_name or "").strip() or None
    full_name = " ".join(
        part for part in [first_name or "", last_name or ""] if part
    ) or username

    now = datetime.utcnow()
    otp = f"{randbelow(1000000):06d}"
    registration_otp_store[email] = {
        "otp": otp,
        "created_at": now,
        "expires_at": now + timedelta(minutes=RESET_OTP_EXPIRY_MINUTES),
        "attempts": 0,
        "payload": {
            "username": username,
            "email": email,
            "phone_str": phone_str,
            "password_hash": password_hash,
            "nic_digits": nic_digits,
            "phone_digits": phone_digits,
            "dob": data.dob,
            "address": (data.address or "").strip(),
            "first_name": first_name,
            "last_name": last_name,
            "full_name": full_name,
            "role": selected_role,
            "gender": selected_gender,
        },
    }
    background_tasks.add_task(_send_otp_email_bg, email, otp, "registration")
    return {
        "success": True,
        "requires_email_verification": True,
        "message": "A 6-digit verification code has been sent to your email. Enter the code to create your account.",
        "email": email,
        "masked_email": _mask_email(email),
    }


@router.post("/resend-registration-otp")
async def resend_registration_otp(
    data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
):
    email = data.email.strip().lower()
    stored = registration_otp_store.get(email)
    if not stored:
        raise HTTPException(status_code=400, detail="No pending registration found for this email. Please submit the form again.")

    now = datetime.utcnow()
    otp = f"{randbelow(1000000):06d}"
    stored["otp"] = otp
    stored["created_at"] = now
    stored["expires_at"] = now + timedelta(minutes=RESET_OTP_EXPIRY_MINUTES)
    stored["attempts"] = 0
    background_tasks.add_task(_send_otp_email_bg, email, otp, "registration")
    return {
        "success": True,
        "message": "A new verification code has been sent to your email.",
        "masked_email": _mask_email(email),
    }


@router.post("/verify-registration-otp", status_code=201)
async def verify_registration_otp(
    data: VerifyRegistrationOtpRequest,
    db: Session = Depends(get_db),
):
    email = data.email.strip().lower()
    stored = registration_otp_store.get(email)
    if not stored or datetime.utcnow() > stored["expires_at"]:
        registration_otp_store.pop(email, None)
        raise HTTPException(status_code=400, detail="Invalid or expired verification code")

    stored["attempts"] += 1
    if stored["attempts"] > RESET_OTP_MAX_ATTEMPTS:
        registration_otp_store.pop(email, None)
        raise HTTPException(status_code=429, detail="Too many incorrect attempts. Please register again.")

    if data.otp != stored["otp"]:
        raise HTTPException(status_code=400, detail="Invalid or expired verification code")

    payload = stored["payload"]
    if db.query(User).filter(User.email.ilike(payload["email"])).first():
        registration_otp_store.pop(email, None)
        raise HTTPException(status_code=400, detail="An account with this email already exists")

    if db.query(User).filter(User.name == payload["username"]).first():
        registration_otp_store.pop(email, None)
        raise HTTPException(status_code=400, detail="This username is already taken")

    if payload.get("nic_digits") and _nic_exists(db, payload["nic_digits"]):
        registration_otp_store.pop(email, None)
        raise HTTPException(status_code=400, detail="An account with this NIC already exists")

    _sync_sequence(db, "users")
    selected_role = payload.get("role", "Worker")
    new_user = User(
        name=payload["username"],
        first_name=payload.get("first_name"),
        last_name=payload.get("last_name"),
        email=payload["email"],
        phone_num=payload["phone_str"] or None,
        password=payload["password_hash"],
        role=selected_role,
        status="pending",
        gender=payload.get("gender"),
        nic=payload.get("nic_digits") or None,
        dob=payload.get("dob"),
        address=payload.get("address") or None,
    )
    db.add(new_user)
    db.flush()

    db.add(
        ActivityLog(
            user_id=new_user.id,
            action="User Registered",
            details=f"Self-registered account for {new_user.name} ({selected_role})",
        )
    )

    if selected_role == "Worker":
        if not (payload.get("nic_digits") and payload.get("dob") and payload.get("address") and payload.get("phone_digits")):
            registration_otp_store.pop(email, None)
            raise HTTPException(
                status_code=400,
                detail="Missing required Worker profile fields (NIC, Date of Birth, Address, Phone Number). Please register again.",
            )
        db.add(
            Worker(
                id=new_user.id,
                name=payload["full_name"],
                first_name=payload.get("first_name"),
                last_name=payload.get("last_name"),
                NIC=int(payload["nic_digits"]),
                dob=payload["dob"],
                address=payload["address"],
                email=payload["email"],
                phone_num=int(payload["phone_digits"]),
                gender=payload.get("gender"),
                assigned_block=None,
                password=payload["password_hash"],
            )
        )

    db.commit()
    db.refresh(new_user)
    registration_otp_store.pop(email, None)
    return {
        "success": True,
        "message": "Your account has been created. Please wait for administrator approval — this may take some time.",
        "user_id": new_user.id,
        "username": new_user.name,
        "role": new_user.role,
        "status": new_user.status,
    }


@router.post("/resend-otp")
async def resend_otp(
    data: ResendOtpRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    target_user_id = _resolve_challenge_user_id(data.user_id, data.challenge_id)
    user = db.query(User).filter(User.id == target_user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    _check_otp_lockout(user.id)

    method = (data.method or "email").lower()
    if method not in ("email", "sms"):
        raise HTTPException(status_code=400, detail="Unsupported verification method")

    worker = db.query(Worker).filter(Worker.id == user.id).first()
    phone = user.phone_num or (str(worker.phone_num) if worker and worker.phone_num else "")
    if method == "email" and not user.email:
        raise HTTPException(status_code=400, detail="User email is not configured")
    if method == "sms" and not phone:
        raise HTTPException(status_code=400, detail="User phone number is not configured")

    _check_otp_lockout(user.id)

    otp = f"{randbelow(1000000):06d}"
    otp_store[user.id] = {
        "otp": otp,
        "expires_at": datetime.utcnow() + timedelta(minutes=5),
        "attempts": 0,
    }
    print(f"[TEE OTP] Resend OTP ({method}) for user {user.name}: {otp}", flush=True)

    delivery = "console"
    if method == "email" and user.email:
        background_tasks.add_task(_send_otp_email_bg, user.email, otp, "2FA")
        delivery = "sent"
    elif method == "sms" and os.getenv("TEXTLK_API_TOKEN", "").strip():
        try:
            await send_sms(
                recipient=phone,
                message=f"TEE verification code: {otp}. This code will expire in 5 minutes.",
            )
            delivery = "sent"
        except Exception as exc:
            print("SMS sending error:", repr(exc))

    return {
        "success": True,
        "message": "Verification code sent",
        "delivery_method": method,
        "delivery_status": delivery,
        "masked_email": _mask_email(user.email),
        "masked_phone": _mask_phone(phone),
        "expires_in_seconds": 300,
    }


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


_optional_bearer = HTTPBearer(auto_error=False)


@router.post("/logout")
async def logout(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_optional_bearer),
    db: Session = Depends(get_db),
):
    if credentials and credentials.credentials:
        token = credentials.credentials
        user_id_int = None
        expires_at = None
        try:
            payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
            sub = payload.get("sub")
            if sub is not None:
                user_id_int = int(sub)
            exp = payload.get("exp")
            if exp is not None:
                expires_at = datetime.utcfromtimestamp(exp)
        except (JWTError, TypeError, ValueError):
            pass

        if not db.query(RevokedToken).filter(RevokedToken.token == token).first():
            db.add(RevokedToken(token=token, expires_at=expires_at))
        if user_id_int is not None:
            user = db.query(User).filter(User.id == user_id_int).first()
            if user:
                db.add(ActivityLog(user_id=user.id, action="Logout", details=f"User {user.name} logged out"))
        db.commit()
    return {"success": True, "message": "Logged out"}


@router.post("/forgot-password")
async def forgot_password(
    data: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    email = data.email.strip().lower()
    user = db.query(User).filter(User.email.ilike(email)).first()
    response = {"success": True, "message": "If the email is registered, a password reset code will be sent."}
    if not user:
        return response

    now = datetime.utcnow()
    previous = reset_otp_store.get(email)
    if previous and (now - previous["created_at"]).total_seconds() < RESET_OTP_RESEND_SECONDS:
        return response

    otp = f"{randbelow(1_000_000):06d}"
    reset_otp_store[email] = {
        "user_id": user.id,
        "otp": otp,
        "created_at": now,
        "expires_at": now + timedelta(minutes=RESET_OTP_EXPIRY_MINUTES),
        "attempts": 0,
    }
    background_tasks.add_task(_send_otp_email_bg, user.email, otp, "password reset")
    return response


@router.post("/verify-reset-otp")
async def verify_reset_otp(data: VerifyResetOtpRequest):
    email = data.email.strip().lower()
    stored = reset_otp_store.get(email)
    if not stored or datetime.utcnow() > stored["expires_at"]:
        reset_otp_store.pop(email, None)
        raise HTTPException(status_code=400, detail="Invalid or expired reset code")

    stored["attempts"] += 1
    if stored["attempts"] > RESET_OTP_MAX_ATTEMPTS:
        reset_otp_store.pop(email, None)
        raise HTTPException(status_code=429, detail="Too many incorrect attempts")
    if not __import__("hmac").compare_digest(data.otp, stored["otp"]):
        raise HTTPException(status_code=400, detail="Invalid or expired reset code")

    reset_otp_store.pop(email, None)
    reset_token = token_urlsafe(32)
    password_reset_tokens[reset_token] = {
        "user_id": stored["user_id"],
        "expires_at": datetime.utcnow() + timedelta(minutes=RESET_TOKEN_EXPIRY_MINUTES),
    }
    return {"success": True, "message": "Reset code verified", "reset_token": reset_token,
            "expires_in_minutes": RESET_TOKEN_EXPIRY_MINUTES}


@router.post("/reset-password")
async def reset_password(data: ResetPasswordRequest, db: Session = Depends(get_db)):
    reset_data = password_reset_tokens.get(data.reset_token)
    if not reset_data or datetime.utcnow() > reset_data["expires_at"]:
        password_reset_tokens.pop(data.reset_token, None)
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token")

    user = db.query(User).filter(User.id == reset_data["user_id"]).first()
    if not user:
        password_reset_tokens.pop(data.reset_token, None)
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token")

    if verify_password(data.new_password, user.password):
        raise HTTPException(status_code=400, detail="New password cannot be the same as your current password")

    new_hash = hash_password(data.new_password)
    user.password = new_hash
    worker = db.query(Worker).filter(Worker.id == user.id).first()
    if worker:
        worker.password = new_hash

    db.add(ActivityLog(user_id=user.id, action="Password Reset", details=f"Password reset completed for {user.name}"))
    db.commit()
    password_reset_tokens.pop(data.reset_token, None)
    return {"success": True, "message": "Password reset successful"}
