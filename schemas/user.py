from pydantic import BaseModel
from typing import Optional


class UserResponse(BaseModel):
    id: int
    name: str
    email: str
    phone_num: Optional[str] = None
    role: str
    status: str = "active"
    profile_image: Optional[str] = None

    class Config:
        from_attributes = True
