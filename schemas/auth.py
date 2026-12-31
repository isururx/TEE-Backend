from datetime import date
from typing import Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str
    password: str
    method: str = Field(default="email", pattern=r"^(email|sms)$")


class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=6, max_length=128)
    first_name: Optional[str] = Field(default=None, max_length=100)
    last_name: Optional[str] = Field(default=None, max_length=100)
    nic: Optional[str] = Field(default=None, max_length=32)
    address: Optional[str] = Field(default=None, max_length=255)
    dob: Optional[date] = None
    phone_num: Optional[str] = Field(default=None, max_length=32)
    role: Optional[str] = Field(default="Worker", max_length=32)
    gender: Optional[str] = Field(default=None, max_length=20)


class Verify2FARequest(BaseModel):
    user_id: Optional[int] = None
    challenge_id: Optional[str] = None
    otp: str


class ResendOtpRequest(BaseModel):
    user_id: Optional[int] = None
    challenge_id: Optional[str] = None
    method: str = "email"


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class VerifyResetOtpRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class VerifyRegistrationOtpRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(min_length=20, max_length=256)
    new_password: str = Field(min_length=6, max_length=128)
