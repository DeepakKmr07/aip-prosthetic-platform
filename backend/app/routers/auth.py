"""Authentication router: clinician sign-up (Email ID / Doctor Signing ID), login, profile, and logout."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.auth import (
    check_login_rate_limit,
    clear_login_failures,
    create_session_token,
    ensure_env_admin_user,
    find_user_by_identifier,
    get_current_user,
    hash_password,
    is_auth_required,
    normalize_email,
    normalize_signing_id,
    record_login_failure,
    verify_password,
)
from app.database import get_db
from app.models import ClinicianUser
from app.schemas import AuthStatusResponse, AuthTokenResponse, UserLoginRequest, UserOut, UserRegisterRequest

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(db: Session = Depends(get_db)):
    ensure_env_admin_user(db)
    count = db.query(ClinicianUser).filter(ClinicianUser.is_active.is_(True)).count()
    return AuthStatusResponse(auth_required=is_auth_required(), has_users=count > 0, registration_open=True)


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register_clinician(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    email = normalize_email(payload.email)
    signing_id = normalize_signing_id(payload.signing_id)

    if not email and not signing_id:
        raise HTTPException(
            status_code=422,
            detail="Provide at least an Email ID or a Doctor / Signing ID to register.",
        )

    filters = []
    if email:
        filters.append(func.lower(ClinicianUser.email) == email)
    if signing_id:
        filters.append(func.upper(ClinicianUser.signing_id) == signing_id)

    if filters and db.query(ClinicianUser).filter(or_(*filters)).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this Email ID or Doctor / Signing ID already exists.",
        )

    salt_hex, hash_hex = hash_password(payload.password)
    user = ClinicianUser(
        full_name=payload.full_name.strip(),
        email=email,
        signing_id=signing_id,
        role=payload.role,
        facility_name=payload.facility_name.strip(),
        password_salt=salt_hex,
        password_hash=hash_hex,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token, expires_at = create_session_token(db, user)
    return AuthTokenResponse(access_token=token, expires_at=expires_at, user=UserOut.model_validate(user))


@router.post("/login", response_model=AuthTokenResponse)
def login_clinician(payload: UserLoginRequest, request: Request, db: Session = Depends(get_db)):
    ensure_env_admin_user(db)
    identifier = payload.identifier.strip()
    client_host = request.client.host if request.client else "unknown"
    rate_key = f"{client_host}:{identifier.lower()}"
    check_login_rate_limit(rate_key)

    user = find_user_by_identifier(db, identifier)
    if not user or not user.is_active or not verify_password(payload.password, user.password_salt, user.password_hash):
        record_login_failure(rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Email ID / Doctor Signing ID or password.",
        )

    clear_login_failures(rate_key)
    token, expires_at = create_session_token(db, user)
    return AuthTokenResponse(access_token=token, expires_at=expires_at, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: ClinicianUser = Depends(get_current_user)):
    return UserOut.model_validate(current_user)


@router.post("/logout")
def logout_clinician(request: Request, db: Session = Depends(get_db), current_user: ClinicianUser = Depends(get_current_user)):
    session_row = getattr(request.state, "auth_session", None)
    if session_row is not None:
        session_row.revoked = True
        db.commit()
    return {"logged_out": True, "user_id": current_user.id}
