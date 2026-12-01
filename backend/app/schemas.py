"""Pydantic schemas for request validation and typed API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class CaseCreate(BaseModel):
    patient_ref: str = Field(..., min_length=2, max_length=64)
    amputation_level: Literal["tt", "tf"] = "tt"
    side: Literal["L", "R"] = "L"
    age: int = Field(45, ge=5, le=105)
    sex: Literal["M", "F", "Other"] = "M"
    etiology: Literal["trauma", "vascular", "congenital", "oncology", "infection"] = "trauma"
    time_since_amputation_months: int = Field(18, ge=1, le=900)
    weight_kg: float = Field(78.0, ge=20.0, le=220.0)
    activity_k_level: Literal["K1", "K2", "K3", "K4"] = "K3"
    liner_type: str = "Silicone Cushion"
    liner_thickness_mm: float = Field(3.0, ge=0.0, le=12.0)
    suspension_type: Literal["pin", "suction", "vacuum", "supracondylar", "lanyard"] = "suction"
    soft_tissue_profile: Literal["firm", "moderate", "compliant"] = "moderate"
    scanner_profile: str = "Shining 3D EinScan"
    prescribing_clinician: str = "Dr. M. Rossi"
    tecnico_ortopedico_id: str = "TO-IT-04819"
    notes: str = ""


class CaseUpdate(BaseModel):
    amputation_level: Literal["tt", "tf"] | None = None
    side: Literal["L", "R"] | None = None
    age: int | None = Field(None, ge=5, le=105)
    etiology: str | None = None
    time_since_amputation_months: int | None = Field(None, ge=1, le=900)
    weight_kg: float | None = Field(None, ge=20.0, le=220.0)
    activity_k_level: Literal["K1", "K2", "K3", "K4"] | None = None
    liner_type: str | None = None
    liner_thickness_mm: float | None = Field(None, ge=0.0, le=12.0)
    suspension_type: str | None = None
    soft_tissue_profile: Literal["firm", "moderate", "compliant"] | None = None
    prescribing_clinician: str | None = None
    tecnico_ortopedico_id: str | None = None
    notes: str | None = None


class MeshAssetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    role: str
    file_format: str
    vertex_count: int
    face_count: int
    is_watertight: bool
    volume_ml: float
    bbox_json: dict[str, Any]
    qa_report_json: dict[str, Any]
    created_at: datetime


class LandmarkSetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    source: str
    landmarks_json: dict[str, list[float]]
    registration_metrics_json: dict[str, Any]
    verified_by_clinician: bool
    created_at: datetime


class RectificationRevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    revision_number: int
    ai_tier_used: str
    model_version: str
    zone_params_json: dict[str, float]
    ai_zone_params_json: dict[str, float]
    alignment_params_json: dict[str, float]
    trimline_params_json: dict[str, float]
    brush_strokes_json: list[dict[str, Any]]
    ai_proposal_mesh_id: int | None
    final_rp_mesh_id: int | None
    delta_metrics_json: dict[str, Any]
    is_approved: bool
    approved_by: str
    created_at: datetime


class CamBuildOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    revision_id: int | None
    material_id: str
    wall_thickness_mm: float
    distal_boss_enabled: bool
    adjustable_panel_enabled: bool
    panel_min_stop_mm: float
    panel_max_stop_mm: float
    clinician_signoff: bool
    guardrail_passed: bool
    guardrail_issues_json: list[str]
    stl_path: str
    threemf_path: str
    annex_xiii_path: str
    dossier_json_path: str
    gcode_path: str = ""
    slicer_profile_path: str = ""
    fab_bundle_path: str = ""
    dispatch_log_json: dict[str, Any] = {}
    created_at: datetime


class FollowUpVisitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_id: int
    visit_number: int
    socket_stage: str
    scs_score: float
    peq_score: float
    daily_wear_hours: float
    steps_per_day: int
    symptoms_json: list[str]
    notes: str
    followup_mesh_id: int | None
    volume_drift_pct: float | None
    max_perimeter_drift_pct: float | None
    mdc_exceeded: bool
    troubleshooting_advice_json: list[dict[str, Any]]
    created_at: datetime


class PatientCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    case_code: str
    patient_ref: str
    amputation_level: str
    side: str
    age: int
    sex: str
    etiology: str
    time_since_amputation_months: int
    weight_kg: float
    activity_k_level: str
    iso_p_class: str
    liner_type: str
    liner_thickness_mm: float
    suspension_type: str
    soft_tissue_profile: str
    scanner_profile: str
    prescribing_clinician: str
    tecnico_ortopedico_id: str
    notes: str
    status: str
    created_at: datetime
    updated_at: datetime


class CaseDetailOut(PatientCaseOut):
    meshes: list[MeshAssetOut] = []
    landmarks: list[LandmarkSetOut] = []
    revisions: list[RectificationRevisionOut] = []
    cam_builds: list[CamBuildOut] = []
    followups: list[FollowUpVisitOut] = []


class SampleLimbRequest(BaseModel):
    seed: int = 42
    circumference_scale: float = Field(1.0, ge=0.75, le=1.35)
    length_mm: float | None = Field(None, ge=110.0, le=420.0)


class LandmarksSaveRequest(BaseModel):
    landmarks: dict[str, list[float]]
    verified_by_clinician: bool = True


class AiProposalRequest(BaseModel):
    preferred_tier: Literal["auto", "tier0_rules", "tier1_pca_adm", "tier2_bayesian_ssm"] = "auto"
    lang: Literal["en", "it"] = "en"


class BrushStroke(BaseModel):
    center: list[float] = Field(..., min_length=3, max_length=3)
    radius_mm: float = Field(22.0, ge=5.0, le=80.0)
    displacement_mm: float = Field(1.0, ge=-10.0, le=10.0)
    mode: Literal["sculpt", "smooth"] = "sculpt"


class CadUpdateRequest(BaseModel):
    zone_params: dict[str, float]
    alignment_params: dict[str, float]
    trimline_params: dict[str, float]
    brush_strokes: list[BrushStroke] = []
    approve: bool = False
    approved_by: str = ""


class TroubleshootRequest(BaseModel):
    amputation_level: Literal["tt", "tf"]
    symptoms: list[str]
    current_zone_params: dict[str, float] = {}
    lang: Literal["en", "it"] = "en"


class CamCompileRequest(BaseModel):
    material_id: Literal["mjf_pa12", "fdm_pla", "cf_reinforced", "cnc_carve"] = "mjf_pa12"
    wall_thickness_mm: float = Field(6.5, ge=2.0, le=14.0)
    distal_boss_enabled: bool = True
    adjustable_panel_enabled: bool = False
    panel_min_stop_mm: float = Field(0.0, ge=0.0, le=5.0)
    panel_max_stop_mm: float = Field(8.0, ge=2.0, le=20.0)
    clinician_signoff: bool = False
    compile_geometry: bool = True
    lang: Literal["en", "it"] = "en"


class SliceBuildRequest(BaseModel):
    preferred_engine: Literal["prusaslicer", "curaengine"] = "prusaslicer"
    lang: Literal["en", "it"] = "en"


class PrinterDispatchRequest(BaseModel):
    protocol: Literal["prusalink", "moonraker", "octoprint", "bambu_lan", "central_fab"] = "central_fab"
    printer_url: str = ""
    api_key: str = ""
    device_serial: str = ""
    start_immediately: bool = False
    confirmed_build_plate_clear: bool = False
    confirmed_material_verified: bool = False
    confirmed_post_processing: bool = False
    lang: Literal["en", "it"] = "en"


class FollowUpCreateRequest(BaseModel):
    socket_stage: Literal["check_socket", "definitive_socket"] = "check_socket"
    scs_score: float = Field(8.5, ge=0.0, le=10.0)
    peq_score: float = Field(78.0, ge=0.0, le=100.0)
    daily_wear_hours: float = Field(9.0, ge=0.0, le=24.0)
    steps_per_day: int = Field(4000, ge=0, le=50000)
    symptoms: list[str] = []
    notes: str = ""


class SyntheticDatasetRequest(BaseModel):
    amputation_level: Literal["tt", "tf"] = "tt"
    count: int = Field(24, ge=5, le=200)
    seed: int = 101


class TrainModelRequest(BaseModel):
    amputation_level: Literal["tt", "tf"] = "tt"
    tier: Literal["tier1_pca_adm", "tier2_bayesian_ssm"] = "tier1_pca_adm"
    n_components: int = Field(4, ge=2, le=12)


class UserRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=128)
    email: str | None = Field(default=None, max_length=254)
    signing_id: str | None = Field(default=None, max_length=64)
    role: Literal["physician", "tecnico_ortopedico", "clinician"] = "clinician"
    facility_name: str = Field(default="", max_length=128)
    password: str = Field(..., min_length=8, max_length=128)


class UserLoginRequest(BaseModel):
    identifier: str = Field(..., min_length=2, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str
    email: str | None
    signing_id: str | None
    role: str
    facility_name: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut


class AuthStatusResponse(BaseModel):
    auth_required: bool = True
    has_users: bool
    registration_open: bool = True
