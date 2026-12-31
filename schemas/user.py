from datetime import date
from typing import List, Optional

from pydantic import BaseModel, Field

from app.db.models.user import USER_STATUS_ACTIVE


class UserResponse(BaseModel):
    id: int
    name: str
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: str
    phone_num: Optional[str] = None
    role: str
    status: str = "active"
    gender: Optional[str] = None
    nic: Optional[str] = None
    dob: Optional[date] = None
    address: Optional[str] = None
    profile_image: Optional[str] = None

    class Config:
        from_attributes = True


class UserProfileUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone_num: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    role: Optional[str] = None


class UserRoleUpdate(BaseModel):
    role: str


class UserStatusUpdate(BaseModel):
    status: str


class AdminUserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=6, max_length=128)
    phone_num: Optional[str] = None
    role: str = "Worker"
    status: str = USER_STATUS_ACTIVE
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    gender: Optional[str] = None
    nic: Optional[str] = None
    dob: Optional[date] = None
    address: Optional[str] = None
    assigned_block: Optional[int] = None


class BulkUserCreateRequest(BaseModel):
    users: List[AdminUserCreate]


class ChangePasswordRequest(BaseModel):
    current_password: Optional[str] = None
    new_password: str = Field(min_length=6, max_length=128)


class CompleteProfileRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    phone_num: str = Field(min_length=5, max_length=32)
    nic: Optional[str] = Field(default=None, max_length=32)
    dob: Optional[date] = None
    address: Optional[str] = Field(default=None, max_length=255)
    new_password: Optional[str] = Field(default=None, min_length=6, max_length=128)
