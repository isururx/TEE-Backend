from datetime import date, datetime
from pathlib import Path
from typing import List, Optional
from uuid import uuid4

from fastapi import BackgroundTasks, HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.dependencies.auth import ADMIN_ROLES, normalize_role
from app.core.password import hash_password, verify_password
from app.core.validators import (
    validate_address,
    validate_dob,
    validate_email_format,
    validate_person_name,
    validate_phone,
    validate_username,
)
from app.db.models.activity_log import ActivityLog
from app.db.models.plantation_block import PlantationBlock
from app.db.models.user import (
    USER_STATUS_ACTIVE,
    USER_STATUS_DEACTIVATED,
    USER_STATUS_HOLD,
    USER_STATUS_PENDING,
    VALID_USER_STATUSES,
    User,
)
from app.db.models.worker import Worker
from app.schemas.user import (
    AdminUserCreate,
    BulkUserCreateRequest,
    ChangePasswordRequest,
    CompleteProfileRequest,
    UserProfileUpdate,
    UserRoleUpdate,
    UserStatusUpdate,
)
from app.services.email_service import (
    send_account_status_email,
    send_profile_updated_email,
    send_welcome_credentials_email,
)
from app.services.worker_service import _sync_sequence

AVATAR_DIR = Path(__file__).resolve().parents[2] / "uploads" / "avatars"
ALLOWED_AVATAR_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _send_welcome_email_bg(recipient_email: str, username: str, temporary_password: str, role: str) -> None:
    try:
        send_welcome_credentials_email(
            recipient_email=recipient_email,
            username=username,
            temporary_password=temporary_password,
            role=role,
        )
    except Exception as exc:
        print("Background welcome email error:", type(exc).__name__)


def _send_profile_updated_email_bg(recipient_email: str, username: str, changed_fields: list[str]) -> None:
    try:
        send_profile_updated_email(
            recipient_email=recipient_email,
            username=username,
            changed_fields=changed_fields,
        )
    except Exception as exc:
        print(f"Profile updated email error for {recipient_email}: {exc!r}")


def _send_account_status_email_bg(recipient_email: str, username: str, approved: bool, role: str) -> None:
    try:
        send_account_status_email(
            recipient_email=recipient_email,
            username=username,
            approved=approved,
            role=role,
        )
    except Exception as exc:
        print(f"Account status email error for {recipient_email}: {exc!r}")


def normalize_user_status(raw_status: Optional[str], default: str = USER_STATUS_ACTIVE) -> str:
    if raw_status is None:
        return default
    normalized = raw_status.strip().lower()
    if normalized not in VALID_USER_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status '{raw_status}'. Allowed values: {', '.join(VALID_USER_STATUSES)}",
        )
    return normalized


def _format_joined_and_tenure(created_at) -> tuple[str, str]:
    """Return formatted joined month/year and human-readable tenure."""
    if not created_at:
        return "—", "—"
    joined_str = created_at.strftime("%b %Y")
    days = max(0, (datetime.utcnow() - created_at).days)
    if days < 30:
        return joined_str, "< 1 month"
    months = days // 30
    if months < 12:
        return joined_str, f"{months} month" if months == 1 else f"{months} months"
    years = days // 365
    return joined_str, f"{years} year" if years == 1 else f"{years} years"


def serialize_user_profile(user: User, worker: Optional[Worker]) -> dict:
    user_status = (getattr(user, "status", USER_STATUS_ACTIVE) or USER_STATUS_ACTIVE).strip().lower()
    user_dob = worker.dob if worker and worker.dob else getattr(user, "dob", None)
    joined_str, tenure_str = _format_joined_and_tenure(getattr(user, "created_at", None))
    return {
        "id": user.id,
        "name": user.name,
        "first_name": getattr(user, "first_name", None) or (getattr(worker, "first_name", None) if worker else None),
        "last_name": getattr(user, "last_name", None) or (getattr(worker, "last_name", None) if worker else None),
        "email": user.email,
        "phone_num": user.phone_num or (str(worker.phone_num) if worker and worker.phone_num else ""),
        "role": user.role,
        "status": user_status,
        "gender": getattr(user, "gender", None) or (getattr(worker, "gender", None) if worker else None),
        "nic": str(worker.NIC) if worker and worker.NIC else (getattr(user, "nic", None) or ""),
        "dob": user_dob.isoformat() if user_dob else None,
        "address": worker.address if worker else (getattr(user, "address", None) or ""),
        "employeeId": f"W-{user.id}" if (user.role or "").lower() == "worker" else f"USR-{user.id:03d}",
        "joined": joined_str,
        "tenure": tenure_str,
        "assigned_block": worker.assigned_block if worker else None,
        "profile_image": getattr(user, "profile_image", None),
    }


def _log_activity(db: Session, user_id: Optional[int], action: str, details: str) -> None:
    db.add(ActivityLog(user_id=user_id, action=action, details=details))


def list_users(
    db: Session,
    role: Optional[str] = None,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    skip: int = 0,
    limit: Optional[int] = None,
) -> List[User]:
    query = db.query(User)
    if role:
        query = query.filter(User.role.ilike(role))
    if status_filter is not None and status_filter.strip():
        normalized_filter = normalize_user_status(status_filter)
        query = query.filter(func.lower(User.status) == normalized_filter)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        query = query.filter(
            or_(
                User.name.ilike(pat),
                User.email.ilike(pat),
                User.phone_num.ilike(pat),
                User.role.ilike(pat),
            )
        )
    query = query.order_by(User.name.asc())
    if skip:
        query = query.offset(skip)
    if limit is not None:
        query = query.limit(limit)
    return query.all()


def create_user_by_admin(
    db: Session,
    data: AdminUserCreate,
    current_user: User,
    background_tasks: BackgroundTasks,
) -> dict:
    name = validate_username(data.name, "Username")
    email = validate_email_format(data.email)
    validate_phone(data.phone_num, required=False)
    if db.query(User).filter(User.email.ilike(email)).first():
        raise HTTPException(status_code=400, detail="An account with this email already exists")
    if db.query(User).filter(User.name == name).first():
        raise HTTPException(status_code=400, detail="This username is already taken")

    selected_role = data.role.strip() or "Worker"
    is_worker_role = normalize_role(selected_role) == "worker"

    phone_str = (data.phone_num or "").strip() or None
    phone_digits = "".join(ch for ch in (phone_str or "") if ch.isdigit())
    nic_digits = "".join(ch for ch in (data.nic or "") if ch.isdigit())
    address_str = (data.address or "").strip() or None
    first_name = (data.first_name or "").strip() or None
    last_name = (data.last_name or "").strip() or None
    gender_val = (data.gender or "").strip() or None

    if is_worker_role:
        missing_fields = []
        if not nic_digits:
            missing_fields.append("NIC")
        if not data.dob:
            missing_fields.append("Date of Birth")
        if not address_str:
            missing_fields.append("Address")
        if not phone_digits:
            missing_fields.append("Phone Number")
        if missing_fields:
            raise HTTPException(
                status_code=400,
                detail=f"Missing required Worker fields: {', '.join(missing_fields)}",
            )
        if data.dob >= date.today():
            raise HTTPException(status_code=400, detail="Date of Birth must be in the past")
        if data.assigned_block is not None:
            block_exists = (
                db.query(PlantationBlock.id)
                .filter(PlantationBlock.id == data.assigned_block)
                .first()
            )
            if not block_exists:
                raise HTTPException(status_code=400, detail="Selected plantation block does not exist")

    password_hash = hash_password(data.password)
    _sync_sequence(db, "users")
    new_user = User(
        name=name,
        first_name=first_name,
        last_name=last_name,
        email=email,
        phone_num=phone_str,
        password=password_hash,
        role=selected_role,
        status=normalize_user_status(data.status, USER_STATUS_ACTIVE),
        gender=gender_val,
        nic=nic_digits or None,
        dob=data.dob,
        address=address_str,
    )
    db.add(new_user)
    db.flush()

    worker_record = None
    if is_worker_role:
        worker_full_name = " ".join(p for p in [first_name or "", last_name or ""] if p) or name
        worker_record = Worker(
            id=new_user.id,
            name=worker_full_name,
            first_name=first_name,
            last_name=last_name,
            NIC=int(nic_digits),
            dob=data.dob,
            address=address_str,
            email=email,
            phone_num=int(phone_digits),
            gender=gender_val,
            assigned_block=data.assigned_block,
            password=password_hash,
        )
        db.add(worker_record)
        db.flush()

    _log_activity(db, current_user.id, "Created User", f"Admin {current_user.name} created user {new_user.name} ({new_user.role})")
    db.commit()
    db.refresh(new_user)
    if worker_record is not None:
        db.refresh(worker_record)

    background_tasks.add_task(_send_welcome_email_bg, new_user.email, new_user.name, data.password, new_user.role)
    return serialize_user_profile(new_user, worker_record)


def bulk_create_users(db: Session, data: BulkUserCreateRequest, current_user: User) -> dict:
    if not data.users:
        raise HTTPException(status_code=400, detail="No users provided for bulk creation")

    _sync_sequence(db, "users")
    created = []
    errors = []

    for idx, item in enumerate(data.users, start=1):
        try:
            name = validate_username(item.name, "Username")
            email = validate_email_format(item.email)
            phone_str = validate_phone(item.phone_num, required=False)
        except HTTPException as exc:
            errors.append({"row": idx, "email": (item.email or "").strip(), "error": exc.detail})
            continue
        if db.query(User).filter(User.email.ilike(email)).first():
            errors.append({"row": idx, "email": email, "error": "Email already exists"})
            continue
        if db.query(User).filter(User.name == name).first():
            errors.append({"row": idx, "name": name, "error": "Username already taken"})
            continue

        new_user = User(
            name=name,
            email=email,
            phone_num=phone_str or None,
            password=hash_password(item.password),
            role=item.role.strip() or "Worker",
            status=normalize_user_status(item.status, USER_STATUS_ACTIVE),
        )
        db.add(new_user)
        db.flush()
        created.append(serialize_user_profile(new_user, None))

    if created:
        _log_activity(db, current_user.id, "Created User", f"Admin {current_user.name} bulk-created {len(created)} users")
    db.commit()
    return {"created_count": len(created), "error_count": len(errors), "created": created, "errors": errors}


def get_user_profile(db: Session, user_id: int) -> dict:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    worker = db.query(Worker).filter(Worker.id == user_id).first()
    return serialize_user_profile(user, worker)


def update_user_profile(
    db: Session,
    user_id: int,
    data: UserProfileUpdate,
    current_user: User,
    background_tasks: BackgroundTasks,
) -> dict:
    if data.role is not None and data.role.strip():
        if normalize_role(current_user.role) not in ADMIN_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only administrators can change user roles",
            )
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    changed_fields: list[str] = []
    if data.name is not None and data.name.strip():
        new_name = validate_username(data.name, "Username")
        if db.query(User).filter(User.name == new_name, User.id != user_id).first():
            raise HTTPException(status_code=400, detail="This username is already taken")
        if new_name != user.name:
            user.name = new_name
            changed_fields.append(f"Username: {user.name}")
    if data.email is not None and data.email.strip():
        new_email = validate_email_format(data.email)
        if db.query(User).filter(User.email.ilike(new_email), User.id != user_id).first():
            raise HTTPException(status_code=400, detail="An account with this email already exists")
        if new_email.lower() != (user.email or "").lower():
            user.email = new_email
            changed_fields.append(f"Email: {user.email}")
    phone_val = data.phone_num if data.phone_num is not None else data.phone
    if phone_val is not None:
        validated_phone = validate_phone(phone_val, required=False) or None
        if validated_phone != (user.phone_num or None):
            user.phone_num = validated_phone
            changed_fields.append(f"Phone: {user.phone_num or 'cleared'}")
    if data.address is not None:
        validated_address = validate_address(data.address, required=False) or None
        if validated_address != (getattr(user, "address", None) or None):
            user.address = validated_address
            changed_fields.append(f"Address: {user.address or 'cleared'}")
    if data.role is not None and data.role.strip():
        new_role = data.role.strip()
        if new_role != user.role:
            user.role = new_role
            changed_fields.append(f"Role: {user.role}")

    worker = db.query(Worker).filter(Worker.id == user_id).first()
    if worker:
        if data.name is not None and data.name.strip():
            worker.name = user.name
        if data.email is not None and data.email.strip():
            worker.email = user.email
        if data.address is not None:
            worker.address = user.address or ""
        if phone_val is not None:
            digits = "".join(ch for ch in (user.phone_num or "") if ch.isdigit())
            if digits:
                worker.phone_num = int(digits)

    details_msg = (
        f"Updated profile for {user.name}: {', '.join(changed_fields)}"
        if changed_fields
        else f"Updated profile details for {user.name}"
    )
    _log_activity(db, current_user.id, "Profile Updated", details_msg)
    db.commit()
    db.refresh(user)
    if worker:
        db.refresh(worker)
    if current_user.id != user.id and changed_fields and user.email:
        background_tasks.add_task(_send_profile_updated_email_bg, user.email, user.name, changed_fields)
    return serialize_user_profile(user, worker)


def update_user_role(db: Session, user_id: int, data: UserRoleUpdate) -> dict:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    old_role = user.role
    user.role = data.role.strip()
    _log_activity(db, user.id, "Role Changed", f"Changed {user.name} role: {old_role} -> {user.role}")
    db.commit()
    db.refresh(user)
    worker = db.query(Worker).filter(Worker.id == user_id).first()
    return serialize_user_profile(user, worker)


def update_user_status(
    db: Session,
    user_id: int,
    data: UserStatusUpdate,
    current_user: User,
    background_tasks: BackgroundTasks,
) -> dict:
    new_status = normalize_user_status(data.status)
    if current_user.id == user_id and new_status != USER_STATUS_ACTIVE:
        raise HTTPException(status_code=400, detail="You cannot deactivate or hold your own account")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    current_status = (getattr(user, "status", USER_STATUS_ACTIVE) or USER_STATUS_ACTIVE).strip().lower()
    if current_status == USER_STATUS_DEACTIVATED:
        raise HTTPException(
            status_code=400,
            detail="Permanently deactivated accounts cannot be reactivated or modified",
        )

    user.status = new_status
    if current_status == USER_STATUS_PENDING and new_status == USER_STATUS_ACTIVE:
        action_label = "Approved User"
    elif current_status == USER_STATUS_HOLD and new_status == USER_STATUS_ACTIVE:
        action_label = "Reactivated User"
    elif new_status == USER_STATUS_HOLD:
        action_label = "Put User On Hold"
    elif new_status == USER_STATUS_DEACTIVATED:
        action_label = "Deactivated User"
    else:
        action_label = "Status Changed"

    _log_activity(db, current_user.id, action_label, f"Set {user.name} status to {new_status}")
    db.commit()
    db.refresh(user)

    if current_status == USER_STATUS_PENDING and user.email and new_status in (
        USER_STATUS_ACTIVE,
        USER_STATUS_DEACTIVATED,
        USER_STATUS_HOLD,
    ):
        background_tasks.add_task(
            _send_account_status_email_bg,
            user.email,
            user.name,
            new_status == USER_STATUS_ACTIVE,
            user.role or "Worker",
        )

    worker = db.query(Worker).filter(Worker.id == user_id).first()
    return serialize_user_profile(user, worker)


def change_user_password(db: Session, user_id: int, data: ChangePasswordRequest, current_user: User) -> dict:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if current_user.id == user_id and data.current_password:
        if not verify_password(data.current_password, user.password):
            raise HTTPException(status_code=400, detail="Current password is incorrect")

    if verify_password(data.new_password, user.password):
        raise HTTPException(status_code=400, detail="New password cannot be the same as your current password")

    new_hash = hash_password(data.new_password)
    user.password = new_hash
    worker = db.query(Worker).filter(Worker.id == user_id).first()
    if worker:
        worker.password = new_hash

    _log_activity(db, current_user.id, "Profile Updated", f"Password changed for {user.name}")
    db.commit()
    return {"success": True, "message": "Password updated successfully"}


def save_user_avatar(db: Session, user_id: int, filename: str, content: bytes, current_user: User) -> dict:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_AVATAR_EXTS:
        raise HTTPException(status_code=400, detail="Only PNG, JPG, JPEG, WEBP, or GIF images are allowed")
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image size must be under 5MB")

    AVATAR_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = f"user_{user_id}_{uuid4().hex[:10]}{ext}"
    (AVATAR_DIR / stored_name).write_bytes(content)
    user.profile_image = f"/uploads/avatars/{stored_name}"
    _log_activity(db, current_user.id, "Profile Updated", f"Updated profile image for {user.name}")
    db.commit()
    db.refresh(user)
    worker = db.query(Worker).filter(Worker.id == user_id).first()
    return serialize_user_profile(user, worker)


def remove_user_avatar(db: Session, user_id: int, current_user: User) -> dict:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    existing_path = getattr(user, "profile_image", None)
    if existing_path and existing_path.startswith("/uploads/avatars/"):
        target = (AVATAR_DIR / Path(existing_path).name).resolve()
        try:
            if target.parent == AVATAR_DIR.resolve() and target.is_file():
                target.unlink()
        except OSError:
            pass

    user.profile_image = None
    _log_activity(db, current_user.id, "Profile Updated", f"Removed profile image for {user.name}")
    db.commit()
    db.refresh(user)
    worker = db.query(Worker).filter(Worker.id == user_id).first()
    return serialize_user_profile(user, worker)


def complete_user_profile(db: Session, user_id: int, data: CompleteProfileRequest, current_user: User) -> dict:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    phone_str = validate_phone(data.phone_num, required=True)
    phone_digits = "".join(ch for ch in phone_str if ch.isdigit())
    user.phone_num = phone_str

    if data.new_password:
        if verify_password(data.new_password, user.password):
            raise HTTPException(status_code=400, detail="New password cannot be the same as your temporary password")
        user.password = hash_password(data.new_password)

    role_norm = normalize_role(user.role)
    worker = db.query(Worker).filter(Worker.id == user.id).first()

    if role_norm in {"worker", "field worker"}:
        nic_digits = "".join(ch for ch in (data.nic or "") if ch.isdigit())
        address_str = validate_address(data.address, required=True)
        full_name_str = validate_person_name(data.full_name, "Full name", required=True)
        validated_dob = validate_dob(data.dob, required=True, min_age=16)
        if not nic_digits:
            raise HTTPException(
                status_code=400,
                detail="Full name, NIC, date of birth, and address are required for Field Workers",
            )
        if worker:
            worker.name = full_name_str
            worker.NIC = int(nic_digits)
            worker.dob = validated_dob
            worker.address = address_str
            worker.phone_num = int(phone_digits)
            worker.password = user.password
        else:
            worker = Worker(
                id=user.id,
                name=full_name_str,
                NIC=int(nic_digits),
                dob=validated_dob,
                address=address_str,
                email=user.email,
                phone_num=int(phone_digits),
                assigned_block=None,
                password=user.password,
            )
            db.add(worker)

    _log_activity(db, current_user.id, "Profile Completed", f"Completed onboarding profile for {user.name}")
    db.commit()
    db.refresh(user)
    if worker:
        db.refresh(worker)
    profile = serialize_user_profile(user, worker)
    profile["needs_profile_completion"] = False
    return profile
