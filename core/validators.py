import re
from datetime import date
from email_validator import EmailNotValidError, validate_email as _ev_validate_email
from fastapi import HTTPException

USERNAME_REGEX = re.compile(r"^[A-Za-z_][A-Za-z0-9_ .-]{1,99}$")
PERSON_NAME_REGEX = re.compile(r"^[A-Za-z][A-Za-z .'-]{0,99}$")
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


def validate_person_name(value: str | None, field_label: str = "Name", required: bool = False) -> str:
    """Validate personal name: English letters only (no numbers), optional spaces/dots/hyphens."""
    cleaned = (value or "").strip()
    if not cleaned:
        if required:
            raise HTTPException(status_code=400, detail=f"{field_label} is required")
        return ""
    if not PERSON_NAME_REGEX.match(cleaned) or any(ch.isdigit() for ch in cleaned):
        raise HTTPException(
            status_code=400,
            detail=f"{field_label} must contain only English letters (numbers are not allowed)",
        )
    return cleaned


def validate_email_format(value: str) -> str:
    """Validate and normalize email address, rejecting numbers-only local parts."""
    cleaned = (value or "").strip().lower()
    if not cleaned or not EMAIL_REGEX.match(cleaned):
        raise HTTPException(status_code=400, detail="Please enter a valid email address (e.g., name@example.com)")
    local_part = cleaned.split("@", 1)[0]
    if not any(ch.isalpha() for ch in local_part):
        raise HTTPException(
            status_code=400,
            detail="Email address username cannot be numbers only (e.g., use name@example.com)",
        )
    try:
        info = _ev_validate_email(cleaned, check_deliverability=False)
        return info.normalized.lower()
    except EmailNotValidError:
        raise HTTPException(status_code=400, detail="Please enter a valid email address (e.g., name@example.com)")


def validate_dob(value: date | None, required: bool = False, min_age: int = 16) -> date | None:
    """Validate date of birth: cannot be in the future and must meet Sri Lankan min working age (16)."""
    if value is None:
        if required:
            raise HTTPException(status_code=400, detail="Date of birth is required")
        return None
    today = date.today()
    if value > today:
        raise HTTPException(status_code=400, detail="Date of birth cannot be in the future")
    age = today.year - value.year - ((today.month, today.day) < (value.month, value.day))
    if age < min_age:
        raise HTTPException(
            status_code=400,
            detail=f"You must be at least {min_age} years old to register under Sri Lankan labor regulations",
        )
    if age > 120:
        raise HTTPException(status_code=400, detail="Please enter a valid date of birth")
    return value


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
