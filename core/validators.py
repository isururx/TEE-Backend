import re
from fastapi import HTTPException

USERNAME_REGEX = re.compile(r"^[A-Za-z_][A-Za-z0-9_ .-]{1,99}$")
EMAIL_REGEX = re.compile(r"^[^\s@]+@[^\s@]+\.[A-Za-z]{2,}$")


def validate_username(value: str, field_label: str = "Username") -> str:
    """Validate username: starts with letter or '_', contains at least one letter, 2-100 chars."""
    cleaned = (value or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail=f"{field_label} is required")
    if not USERNAME_REGEX.match(cleaned) or not any(ch.isalpha() for ch in cleaned):
        raise HTTPException(
            status_code=400,
            detail=f"{field_label} must start with a letter or '_' and contain letters (numbers-only is not allowed)",
        )
    return cleaned


def validate_email_format(value: str) -> str:
    """Validate and normalize email address."""
    cleaned = (value or "").strip().lower()
    if not cleaned or not EMAIL_REGEX.match(cleaned):
        raise HTTPException(status_code=400, detail="Please enter a valid email address (e.g., name@example.com)")
    return cleaned


def validate_address(value: str | None, required: bool = False) -> str:
    """Validate address: if provided, must be >= 3 chars and contain at least one letter."""
    cleaned = (value or "").strip()
    if not cleaned:
        if required:
            raise HTTPException(status_code=400, detail="Address is required")
        return ""
    if len(cleaned) < 3 or not any(ch.isalpha() for ch in cleaned):
        raise HTTPException(
            status_code=400,
            detail="Address must contain letters and be at least 3 characters (numbers-only is not allowed)",
        )
    return cleaned


def validate_phone(value: str | None, required: bool = False) -> str:
    """Validate phone number: no letters, 9 to 15 digits."""
    cleaned = (value or "").strip()
    if not cleaned:
        if required:
            raise HTTPException(status_code=400, detail="Phone number is required")
        return ""
    if any(ch.isalpha() for ch in cleaned):
        raise HTTPException(status_code=400, detail="Phone number cannot contain letters")
    digits = "".join(ch for ch in cleaned if ch.isdigit())
    if len(digits) < 9 or len(digits) > 15:
        raise HTTPException(status_code=400, detail="Phone number must contain 9 to 15 digits")
    return cleaned
