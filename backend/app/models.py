"""SQLAlchemy ORM models representing all 6 layers of the AiP clinical platform."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PatientCase(Base):
    """Layer 01 case record with GDPR-pseudonymized clinical intake metadata."""

    __tablename__ = "patient_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    patient_ref: Mapped[str] = mapped_column(String(64), index=True)
    amputation_level: Mapped[str] = mapped_column(String(8), default="tt")  # 'tt' | 'tf'
    side: Mapped[str] = mapped_column(String(2), default="L")  # 'L' | 'R'
    age: Mapped[int] = mapped_column(Integer, default=45)
    sex: Mapped[str] = mapped_column(String(16), default="M")
    etiology: Mapped[str] = mapped_column(String(32), default="trauma")
    time_since_amputation_months: Mapped[int] = mapped_column(Integer, default=18)
    weight_kg: Mapped[float] = mapped_column(Float, default=78.0)
    activity_k_level: Mapped[str] = mapped_column(String(8), default="K3")
    iso_p_class: Mapped[str] = mapped_column(String(8), default="P4")
    liner_type: Mapped[str] = mapped_column(String(64), default="Silicone Cushion")
    liner_thickness_mm: Mapped[float] = mapped_column(Float, default=3.0)
    suspension_type: Mapped[str] = mapped_column(String(32), default="suction")
    soft_tissue_profile: Mapped[str] = mapped_column(String(32), default="moderate")
    scanner_profile: Mapped[str] = mapped_column(String(64), default="Shining 3D EinScan")
    prescribing_clinician: Mapped[str] = mapped_column(String(128), default="Dr. M. Rossi")
    tecnico_ortopedico_id: Mapped[str] = mapped_column(String(64), default="TO-IT-04819")
    notes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="intake")
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("clinician_users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    meshes: Mapped[list[MeshAsset]] = relationship(back_populates="case", cascade="all, delete-orphan")
    landmarks: Mapped[list[LandmarkSet]] = relationship(back_populates="case", cascade="all, delete-orphan")
    revisions: Mapped[list[RectificationRevision]] = relationship(back_populates="case", cascade="all, delete-orphan")
    cam_builds: Mapped[list[CamBuild]] = relationship(back_populates="case", cascade="all, delete-orphan")
    followups: Mapped[list[FollowUpVisit]] = relationship(back_populates="case", cascade="all, delete-orphan")


class MeshAsset(Base):
    """Stores references to immutable raw UP scans, canonical meshes, RPs, and compiled shells."""

    __tablename__ = "mesh_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(32), index=True)  # raw_up, canonical_up, ai_rp, final_rp, compiled_shell, followup_scan
    file_path: Mapped[str] = mapped_column(String(512))
    file_format: Mapped[str] = mapped_column(String(16), default="stl")
    vertex_count: Mapped[int] = mapped_column(Integer, default=0)
    face_count: Mapped[int] = mapped_column(Integer, default=0)
    is_watertight: Mapped[bool] = mapped_column(Boolean, default=False)
    volume_ml: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    qa_report_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[PatientCase] = relationship(back_populates="meshes")


class LandmarkSet(Base):
    """Layer 02 anatomical landmarks & canonical registration accuracy metrics."""

    __tablename__ = "landmark_sets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(32), default="auto")  # auto | clinician
    landmarks_json: Mapped[dict[str, list[float]]] = mapped_column(JSON, default=dict)
    registration_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    verified_by_clinician: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[PatientCase] = relationship(back_populates="landmarks")


class RectificationRevision(Base):
    """Layer 03/04 versioned AI proposals, clinician CAD zone edits, trimlines, and delta logs."""

    __tablename__ = "rectification_revisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id", ondelete="CASCADE"), index=True)
    revision_number: Mapped[int] = mapped_column(Integer, default=1)
    ai_tier_used: Mapped[str] = mapped_column(String(32), default="tier0_rules")
    model_version: Mapped[str] = mapped_column(String(64), default="rules-v1")
    zone_params_json: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    ai_zone_params_json: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    alignment_params_json: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    trimline_params_json: Mapped[dict[str, float]] = mapped_column(JSON, default=dict)
    brush_strokes_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    ai_proposal_mesh_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_rp_mesh_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    delta_metrics_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[PatientCase] = relationship(back_populates="revisions")


class CamBuild(Base):
    """Layer 05 ISO 10328 guardrail evaluation, compiled STL/3MF, and Annex XIII dossier."""

    __tablename__ = "cam_builds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id", ondelete="CASCADE"), index=True)
    revision_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    material_id: Mapped[str] = mapped_column(String(32), default="mjf_pa12")
    wall_thickness_mm: Mapped[float] = mapped_column(Float, default=6.5)
    distal_boss_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    adjustable_panel_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    panel_min_stop_mm: Mapped[float] = mapped_column(Float, default=0.0)
    panel_max_stop_mm: Mapped[float] = mapped_column(Float, default=8.0)
    clinician_signoff: Mapped[bool] = mapped_column(Boolean, default=False)
    guardrail_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    guardrail_issues_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    stl_path: Mapped[str] = mapped_column(String(512), default="")
    threemf_path: Mapped[str] = mapped_column(String(512), default="")
    annex_xiii_path: Mapped[str] = mapped_column(String(512), default="")
    dossier_json_path: Mapped[str] = mapped_column(String(512), default="")
    gcode_path: Mapped[str] = mapped_column(String(512), default="")
    slicer_profile_path: Mapped[str] = mapped_column(String(512), default="")
    fab_bundle_path: Mapped[str] = mapped_column(String(512), default="")
    dispatch_log_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[PatientCase] = relationship(back_populates="cam_builds")


class FollowUpVisit(Base):
    """Layer 06 clinical follow-up, SCS/PEQ scores, longitudinal volume drift, and troubleshooting."""

    __tablename__ = "followup_visits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("patient_cases.id", ondelete="CASCADE"), index=True)
    visit_number: Mapped[int] = mapped_column(Integer, default=1)
    socket_stage: Mapped[str] = mapped_column(String(32), default="check_socket")
    scs_score: Mapped[float] = mapped_column(Float, default=8.5)
    peq_score: Mapped[float] = mapped_column(Float, default=78.0)
    daily_wear_hours: Mapped[float] = mapped_column(Float, default=9.0)
    steps_per_day: Mapped[int] = mapped_column(Integer, default=4000)
    symptoms_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    followup_mesh_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    volume_drift_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_perimeter_drift_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    mdc_exceeded: Mapped[bool] = mapped_column(Boolean, default=False)
    troubleshooting_advice_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped[PatientCase] = relationship(back_populates="followups")


class TrainingPair(Base):
    """Paired UP/RP canonical scan dataset powering Tier 1 PCA+ADM and Tier 2 Bayesian SSM."""

    __tablename__ = "training_pairs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    amputation_level: Mapped[str] = mapped_column(String(8), index=True)
    source_type: Mapped[str] = mapped_column(String(32), default="synthetic")  # synthetic | clinic_archive | live_delta
    pair_code: Mapped[str] = mapped_column(String(64), unique=True)
    up_mesh_path: Mapped[str] = mapped_column(String(512))
    rp_mesh_path: Mapped[str] = mapped_column(String(512))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scs_weight: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelArtifact(Base):
    """Versioned trained ML weights (PCA+ADM / Bayesian SSM) with cross-validated repeatability metrics."""

    __tablename__ = "model_artifacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    amputation_level: Mapped[str] = mapped_column(String(8), index=True)
    tier: Mapped[str] = mapped_column(String(32))  # tier1_pca_adm | tier2_bayesian_ssm
    version: Mapped[str] = mapped_column(String(64))
    pair_count: Mapped[int] = mapped_column(Integer, default=0)
    n_components: Mapped[int] = mapped_column(Integer, default=4)
    explained_variance_ratio: Mapped[float] = mapped_column(Float, default=0.0)
    cv_rmse_mm: Mapped[float] = mapped_column(Float, default=0.0)
    cv_p95_mm: Mapped[float] = mapped_column(Float, default=0.0)
    mpt_p95_mm: Mapped[float] = mapped_column(Float, default=0.0)
    artifact_path: Mapped[str] = mapped_column(String(512))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ClinicianUser(Base):
    """Registered clinician account supporting Email ID and/or Doctor / Signing ID login."""

    __tablename__ = "clinician_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(128))
    email: Mapped[str | None] = mapped_column(String(254), unique=True, nullable=True, index=True)
    signing_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    role: Mapped[str] = mapped_column(String(32), default="clinician")  # physician | tecnico_ortopedico | clinician | admin
    facility_name: Mapped[str] = mapped_column(String(128), default="")
    password_salt: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(256))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sessions: Mapped[list[UserSession]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    """Revocable clinician login session tracked in SQLite alongside signed Bearer tokens."""

    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("clinician_users.id", ondelete="CASCADE"), index=True)
    token_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[ClinicianUser] = relationship(back_populates="sessions")
