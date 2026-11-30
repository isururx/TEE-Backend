from datetime import date
from pydantic import BaseModel
from typing import Optional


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
