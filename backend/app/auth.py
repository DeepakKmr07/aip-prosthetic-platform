"""Clinician authentication, password hashing (scrypt), signed sessions, and route dependencies."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import get_data_dir
from app.database import get_db
from app.models import ClinicianUser, UserSession

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SIGNING_ID_RE = re.compile(r"^[A-Za-z0-9._-]{3,64}$")
SESSION_LIFETIME_HOURS = 12

_LOGIN_FAILURES: dict[str, list[float]] = defaultdict(list)
_RATE_WINDOW_SEC = 300.0
_MAX_FAILURES = 10


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def normalize_email(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    if len(cleaned) > 254 or not EMAIL_RE.match(cleaned):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return cleaned


def normalize_signing_id(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip().upper()
    if not cleaned:
        return None
    if not SIGNING_ID_RE.match(cleaned):
        raise HTTPException(
            status_code=422,
            detail="Doctor / Signing ID must be 3-64 characters using letters, digits, '.', '_', or '-'.",
        )
    return cleaned


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Hash password with stdlib scrypt and a 16-byte cryptographic random salt."""
    if len(password) < 8:
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters long.")
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=64,
    )
    return salt.hex(), digest.hex()


def verify_password(password: str, salt_hex: str, stored_hash_hex: str) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=16384,
            r=8,
            p=1,
            dklen=64,
        )
        return hmac.compare_digest(digest.hex(), stored_hash_hex)
    except Exception:
        return False


def _get_session_secret() -> bytes:
    env_secret = os.environ.get("AIP_SESSION_SECRET", "").strip()
    if env_secret:
        return hashlib.sha256(env_secret.encode("utf-8")).digest()

    secret_path: Path = get_data_dir() / ".session_secret"
    if secret_path.exists():
        raw = secret_path.read_text(encoding="utf-8").strip()
        if len(raw) >= 32:
            return bytes.fromhex(raw) if re.fullmatch(r"[0-9a-fA-F]{64}", raw) else hashlib.sha256(raw.encode("utf-8")).digest()

    generated = secrets.token_hex(32)
    secret_path.write_text(generated, encoding="utf-8")
    return bytes.fromhex(generated)


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def create_session_token(db: Session, user: ClinicianUser) -> tuple[str, datetime]:
    """Create a database-backed signed session token."""
    now = utcnow()
    expires = now + timedelta(hours=SESSION_LIFETIME_HOURS)
    token_id = secrets.token_hex(24)

    session_row = UserSession(
        user_id=user.id,
        token_id=token_id,
        expires_at=expires,
        revoked=False,
    )
    user.last_login_at = now
    db.add(session_row)
    db.commit()

    payload = {
        "sub": user.id,
        "jti": token_id,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(expires.timestamp()),
    }
    payload_b64 = _b64u_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(_get_session_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"aip_v1.{payload_b64}.{_b64u_encode(sig)}", expires


def verify_bearer_token(db: Session, token: str) -> tuple[ClinicianUser, UserSession] | None:
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != "aip_v1":
        return None
    _, payload_b64, sig_b64 = parts
    expected_sig = hmac.new(_get_session_secret(), payload_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64u_decode(sig_b64)
    except (binascii.Error, ValueError):
        return None
    if not hmac.compare_digest(expected_sig, provided_sig):
        return None

    try:
        payload = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None

    token_id = payload.get("jti")
    user_id = payload.get("sub")
    if not isinstance(token_id, str) or not isinstance(user_id, int):
        return None

    session_row = (
        db.query(UserSession)
        .filter(UserSession.token_id == token_id, UserSession.user_id == user_id)
        .first()
    )
    if not session_row or session_row.revoked or _as_utc(session_row.expires_at) <= utcnow():
        return None

    user = db.query(ClinicianUser).filter(ClinicianUser.id == user_id, ClinicianUser.is_active.is_(True)).first()
    if not user:
        return None
    return user, session_row


def find_user_by_identifier(db: Session, identifier: str) -> ClinicianUser | None:
    raw = identifier.strip()
    if not raw:
        return None
    lowered = raw.lower()
    uppered = raw.upper()
    return (
        db.query(ClinicianUser)
        .filter(
            or_(
                func.lower(ClinicianUser.email) == lowered,
                func.upper(ClinicianUser.signing_id) == uppered,
            )
        )
        .first()
    )


def ensure_env_admin_user(db: Session) -> ClinicianUser | None:
    """Provision optional env-configured operator user without hardcoding secrets in source."""
    env_user = os.environ.get("AIP_BASIC_AUTH_USER", "").strip()
    env_pass = os.environ.get("AIP_BASIC_AUTH_PASSWORD", "").strip()
    if not env_user or not env_pass or len(env_pass) < 8:
        return None

    existing = find_user_by_identifier(db, env_user)
    if existing:
        return existing

    email_val = env_user.lower() if "@" in env_user and EMAIL_RE.match(env_user) else None
    signing_val = None if email_val else (env_user.upper() if SIGNING_ID_RE.match(env_user) else None)
    if not email_val and not signing_val:
        return None

    salt_hex, hash_hex = hash_password(env_pass)
    user = ClinicianUser(
        full_name=f"Clinician ({env_user})",
        email=email_val,
        signing_id=signing_val,
        role="admin",
        facility_name="Workstation Admin",
        password_salt=salt_hex,
        password_hash=hash_hex,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def check_login_rate_limit(key: str) -> None:
    now = time.monotonic()
    recent = [ts for ts in _LOGIN_FAILURES.get(key, []) if now - ts < _RATE_WINDOW_SEC]
    _LOGIN_FAILURES[key] = recent
    if len(recent) >= _MAX_FAILURES:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Please wait a few minutes and try again.",
        )


def record_login_failure(key: str) -> None:
    _LOGIN_FAILURES[key].append(time.monotonic())


def clear_login_failures(key: str) -> None:
    _LOGIN_FAILURES.pop(key, None)


def _check_optional_env_basic_auth(auth_header: str, db: Session) -> ClinicianUser | None:
    """Allow headless API Basic Auth only when AIP_BASIC_AUTH_USER & AIP_BASIC_AUTH_PASSWORD are set."""
    req_user = os.environ.get("AIP_BASIC_AUTH_USER", "").strip()
    req_pass = os.environ.get("AIP_BASIC_AUTH_PASSWORD", "").strip()
    if not req_user or not req_pass or not auth_header.lower().startswith("basic "):
        return None
    try:
        decoded = base64.b64decode(auth_header.split(" ", 1)[1]).decode("utf-8", errors="replace")
        u, p = decoded.split(":", 1)
    except Exception:
        return None
    if not (secrets.compare_digest(u, req_user) and secrets.compare_digest(p, req_pass)):
        return None

    user = find_user_by_identifier(db, req_user) or ensure_env_admin_user(db)
    if user:
        return user
    return ClinicianUser(
        id=0,
        full_name=req_user,
        email=None,
        signing_id=req_user.upper(),
        role="admin",
        facility_name="Env Operator",
        password_salt="",
        password_hash="",
        is_active=True,
    )


def is_auth_required() -> bool:
    """Return True only when clinician authentication gate is explicitly enabled."""
    return os.environ.get("AIP_REQUIRE_AUTH", "false").strip().lower() in {"1", "true", "yes", "on"}


def get_current_user(request: Request, db: Session = Depends(get_db)) -> ClinicianUser:
    """Resolve authenticated clinician session, or open-access operator when auth is disabled."""
    auth_header = request.headers.get("authorization", "")

    if auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        resolved = verify_bearer_token(db, token)
        if resolved:
            user, session_row = resolved
            request.state.auth_user = user
            request.state.auth_session = session_row
            return user

    basic_user = _check_optional_env_basic_auth(auth_header, db)
    if basic_user is not None:
        request.state.auth_user = basic_user
        request.state.auth_session = None
        return basic_user

    if not is_auth_required():
        open_user = ClinicianUser(
            id=0,
            full_name="Dr. M. Rossi",
            email=None,
            signing_id="TO-IT-04819",
            role="clinician",
            facility_name="AiP Open Clinical Studio",
            password_salt="",
            password_hash="",
            is_active=True,
            created_at=utcnow(),
            last_login_at=None,
        )
        request.state.auth_user = open_user
        request.state.auth_session = None
        return open_user

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Sign in with your Email ID or Doctor / Signing ID.",
    )
