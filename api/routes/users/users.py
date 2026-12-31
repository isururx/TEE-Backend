from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.api.dependencies.auth import (
    ADMIN_ROLES,
    MANAGEMENT_ROLES,
    OPERATIONS_ROLES,
    get_current_user,
    require_roles,
    require_self_or_roles,
)
from app.db.database import get_db
from app.db.models.user import User
from app.schemas.user import (
    AdminUserCreate,
    BulkUserCreateRequest,
    ChangePasswordRequest,
    CompleteProfileRequest,
    UserProfileUpdate,
    UserResponse,
    UserRoleUpdate,
    UserStatusUpdate,
)
from app.services import user_service

router = APIRouter()


@router.get("", response_model=List[UserResponse])
def get_users(
    role: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: Optional[int] = Query(None, ge=1, le=500),
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(OPERATIONS_ROLES)),
):
    return user_service.list_users(db, role=role, search=search, status_filter=status, skip=skip, limit=limit)


@router.post("", status_code=201)
def create_user_by_admin(
    data: AdminUserCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_ROLES)),
):
    return user_service.create_user_by_admin(db, data, current_user, background_tasks)


@router.post("/bulk", status_code=201)
def bulk_create_users(
    data: BulkUserCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_ROLES)),
):
    return user_service.bulk_create_users(db, data, current_user)


@router.get("/{user_id}")
def get_user_profile(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(user_id, current_user, MANAGEMENT_ROLES)
    return user_service.get_user_profile(db, user_id)


@router.put("/{user_id}")
def update_user_profile(
    user_id: int,
    data: UserProfileUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(user_id, current_user, ADMIN_ROLES)
    return user_service.update_user_profile(db, user_id, data, current_user, background_tasks)


@router.patch("/{user_id}/role")
def update_user_role(
    user_id: int,
    data: UserRoleUpdate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles(ADMIN_ROLES)),
):
    return user_service.update_user_role(db, user_id, data)


@router.patch("/{user_id}/status")
def update_user_status(
    user_id: int,
    data: UserStatusUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(ADMIN_ROLES)),
):
    return user_service.update_user_status(db, user_id, data, current_user, background_tasks)


@router.post("/{user_id}/change-password")
def change_password(
    user_id: int,
    data: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(user_id, current_user, ADMIN_ROLES)
    return user_service.change_user_password(db, user_id, data, current_user)


@router.post("/{user_id}/avatar")
async def upload_profile_avatar(
    user_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(user_id, current_user, ADMIN_ROLES)
    content = await file.read()
    return user_service.save_user_avatar(db, user_id, file.filename or "", content, current_user)


@router.delete("/{user_id}/avatar")
def delete_profile_avatar(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(user_id, current_user, ADMIN_ROLES)
    return user_service.remove_user_avatar(db, user_id, current_user)


@router.post("/{user_id}/complete-profile")
def complete_user_profile(
    user_id: int,
    data: CompleteProfileRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_self_or_roles(user_id, current_user, ADMIN_ROLES)
    return user_service.complete_user_profile(db, user_id, data, current_user)
