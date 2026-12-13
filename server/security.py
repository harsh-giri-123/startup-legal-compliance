"""Password hashing, tokens and input validation / sanitisation (server-side; the browser is never trusted)."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import re
import secrets
import unicodedata

SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, **SCRYPT)
    return "scrypt$%d$%d$%d$%s$%s" % (SCRYPT["n"], SCRYPT["r"], SCRYPT["p"],
                                       base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(base64.b64decode(dk)))
        return hmac.compare_digest(got, base64.b64decode(dk))
    except Exception:
        return False


DUMMY_HASH = hash_password(secrets.token_hex(8))   # equalises timing for unknown e-mail addresses


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------- validation
class ValidationError(Exception):
    def __init__(self, errors: dict):
        super().__init__("validation failed")
        self.errors = errors


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(v, field, errors, *, required=False, max_len=200, multiline=False, pattern=None, pattern_msg=None):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        if required:
            errors[field] = "This field is required."
        return None
    if not isinstance(v, str):
        errors[field] = "Must be text."
        return None
    v = unicodedata.normalize("NFC", _CTRL.sub("", v)).strip()
    if not multiline:
        v = re.sub(r"\s+", " ", v)
    if len(v) > max_len:
        errors[field] = f"Must be at most {max_len} characters."
        return None
    if pattern and not re.fullmatch(pattern, v):
        errors[field] = pattern_msg or "Invalid format."
        return None
    return v


def clean_int(v, field, errors, *, required=False, min_v=0, max_v=10 ** 15):
    if v is None or v == "":
        if required:
            errors[field] = "This field is required."
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        errors[field] = "Must be a whole number."
        return None
    try:
        f = float(v)
    except ValueError:
        errors[field] = "Must be a whole number."
        return None
    if f != int(f):
        errors[field] = "Must be a whole number."
        return None
    i = int(f)
    if i < min_v or i > max_v:
        errors[field] = f"Must be between {min_v:,} and {max_v:,}."
        return None
    return i


def clean_float(v, field, errors, *, min_v=0.0, max_v=100.0):
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        errors[field] = "Must be a number."
        return None
    if isinstance(v, bool) or not (min_v <= f <= max_v):
        errors[field] = f"Must be between {min_v:g} and {max_v:g}."
        return None
    return round(f, 4)


def clean_date(v, field, errors, *, required=False, not_after=None, not_before="1950-01-01"):
    if v is None or v == "":
        if required:
            errors[field] = "This field is required."
        return None
    if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        errors[field] = "Use the format YYYY-MM-DD."
        return None
    try:
        d = dt.date.fromisoformat(v)
    except ValueError:
        errors[field] = "Not a valid date."
        return None
    if not_before and d < dt.date.fromisoformat(not_before):
        errors[field] = f"Must be on or after {not_before}."
        return None
    if not_after and d > not_after:
        errors[field] = f"Must not be after {not_after.isoformat()}."
        return None
    return v


def clean_enum(v, field, errors, allowed, *, required=False):
    if v is None or v == "":
        if required:
            errors[field] = "This field is required."
        return None
    if v not in allowed:
        errors[field] = "Choose one of: " + ", ".join(map(str, allowed)) + "."
        return None
    return v


def clean_bool(v, field, errors):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    errors[field] = "Must be true, false or empty."
    return None


EMAIL_RE = r"[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}"
CIN_RE = r"[LU]\d{5}[A-Z]{2}\d{4}(PTC|OPC)\d{6}"
DIN_RE = r"\d{8}"
PIN_RE = r"[1-9]\d{5}"
FY_RE = r"(\d{4})-(\d{2})"


def check_fy(v, field, errors):
    v = clean_text(v, field, errors, required=True, max_len=7, pattern=FY_RE, pattern_msg="Use the format 2025-26.")
    if v and (int(v[:4]) + 1) % 100 != int(v[5:]):
        errors[field] = "The two years must be consecutive, e.g. 2025-26."
        return None
    if v and not (2000 <= int(v[:4]) <= 2100):
        errors[field] = "Financial year out of range."
        return None
    return v
