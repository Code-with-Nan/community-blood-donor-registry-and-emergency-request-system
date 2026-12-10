"""Validation helpers shared by auth, donor and request forms."""
from __future__ import annotations

import re
from datetime import date, datetime

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-()]{8,17}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,119}$")


def clean(value) -> str:
    return (value or "").strip() if isinstance(value, str) else ""


def clean_multiline(value, limit: int = 1000) -> str:
    return clean(value)[:limit]


def valid_email(value: str) -> bool:
    return bool(EMAIL_RE.match(value)) and len(value) <= 190


def normalise_phone(value: str) -> str:
    digits = re.sub(r"[^\d+]", "", value or "")
    if digits.startswith("+91") and len(digits) == 13:
        return digits
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if digits.startswith("91") and len(digits) == 12:
        return "+" + digits
    return digits


def valid_phone(value: str) -> bool:
    raw = clean(value)
    if not PHONE_RE.match(raw):
        return False
    digits = re.sub(r"\D", "", raw)
    return 10 <= len(digits) <= 13


def valid_password(value: str) -> tuple[bool, str]:
    if len(value or "") < 8:
        return False, "Use at least 8 characters."
    if not re.search(r"[A-Za-z]", value):
        return False, "Include at least one letter."
    if not re.search(r"\d", value):
        return False, "Include at least one number."
    return True, ""


def parse_int(value, default=None):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError, AttributeError):
        return default


def parse_date(value) -> date | None:
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def parse_datetime_local(value) -> datetime | None:
    value = (value or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except (TypeError, ValueError):
            continue
    return None


def age_from(dob: date | None) -> int | None:
    if not dob:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
