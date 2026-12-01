"""Tier 1 (PCA + Average Displacement Model) and Tier 2 (Multi-Site PCA + Bayesian Ridge SSM).

Operates on vertex-correspondent 3,361-vertex canonical meshes (RP - UP displacement vectors)
and reports cross-validated error against manual repeatability (3.60 mm 95% / 2.87 mm MPT).

Security (SEC-03): Model artifacts are serialized strictly using NumPy .npz matrices + JSON
manifests (`allow_pickle=False`) with zero pickle usage.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import numpy as np
from sklearn.decomposition import PCA
from sklearn.linear_model import BayesianRidge, Ridge
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler

from app.config import (
    CANONICAL_N_THETA,
    CANONICAL_N_Z,
    CANONICAL_VERTEX_COUNT,
    MANUAL_REPEATABILITY_95_MM,
    MPT_REPEATABILITY_MM,
    get_models_dir,
)
from app.geometry.mesh_io import MeshData, load_mesh
from app.geometry.rectification import get_default_alignment, get_default_trimline, get_zone_specs


ETIOLOGY_LIST = ["trauma", "vascular", "congenital", "oncology", "infection"]
TISSUE_LIST = ["firm", "moderate", "compliant"]
SUSPENSION_LIST = ["pin", "suction", "vacuum", "supracondylar", "lanyard"]


def encode_clinical_features(meta: dict[str, Any], up_mesh: MeshData) -> np.ndarray:
    """Encode structured patient intake metadata + baseline limb morphology into numeric vector."""
    verts = up_mesh.vertices
    z_span = float(np.max(verts[:, 2]) - np.min(verts[:, 2]))
    mean_r = float(np.mean(np.hypot(verts[:, 0], verts[:, 1])))

    age = float(meta.get("age", 45))
    months = float(meta.get("time_since_amputation_months", 18))
    weight = float(meta.get("weight_kg", 78.0))
    liner = float(meta.get("liner_thickness_mm", 3.0))

    et_vec = [1.0 if meta.get("etiology", "trauma") == e else 0.0 for e in ETIOLOGY_LIST]
    tis_vec = [1.0 if meta.get("soft_tissue_profile", "moderate") == t else 0.0 for t in TISSUE_LIST]
    sus_vec = [1.0 if meta.get("suspension_type", "suction") == s else 0.0 for s in SUSPENSION_LIST]

    return np.array([age, months, weight, liner, z_span, mean_r, *et_vec, *tis_vec, *sus_vec], dtype=np.float64)


def compute_signed_radial_displacement(up_mesh: MeshData, rp_mesh: MeshData) -> np.ndarray:
    """Compute signed radial + distal-axial scalar displacement (mm) from UP to RP on canonical grid."""
    up_v = up_mesh.vertices
    rp_v = rp_mesh.vertices
    if len(up_v) != CANONICAL_VERTEX_COUNT or len(rp_v) != CANONICAL_VERTEX_COUNT:
        raise ValueError(f"Expected canonical {CANONICAL_VERTEX_COUNT}-vertex meshes, got {len(up_v)} and {len(rp_v)}.")

    diff = rp_v - up_v
    r_up = np.hypot(up_v[:, 0], up_v[:, 1])
    radial_dirs = np.zeros_like(up_v)
    nz = r_up > 1e-4
    radial_dirs[nz, 0] = up_v[nz, 0] / r_up[nz]
    radial_dirs[nz, 1] = up_v[nz, 1] / r_up[nz]
    radial_dirs[~nz, 2] = -1.0

    return np.einsum("ij,ij->i", diff, radial_dirs)


def _evaluate_error_metrics(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    amputation_level: Literal["tt", "tf"],
) -> dict[str, float]:
    abs_err = np.abs(y_true - y_pred)
    rmse = float(np.sqrt(np.mean((y_true - y_pred) ** 2)))
    p95 = float(np.percentile(abs_err, 95))

    n_samples = y_true.shape[0]
    rings_err = abs_err[:, :-1].reshape(n_samples, CANONICAL_N_Z, CANONICAL_N_THETA)
    if amputation_level == "tt":
        zone_err = rings_err[:, 17:23, np.r_[0:15, 105:120]]
    else:
        zone_err = rings_err[:, 19:25, 0:30]
    mpt_p95 = float(np.percentile(zone_err, 95))
    return {
        "cv_rmse_mm": round(rmse, 3),
        "cv_p95_mm": round(p95, 3),
        "mpt_p95_mm": round(mpt_p95, 3),
    }


def _manifest_path_for(npz_path: Path) -> Path:
    return npz_path.with_suffix(".json")


def _save_ssm_bundle(
    npz_path: Path,
    manifest: dict[str, Any],
    adm_mean: np.ndarray,
    pca: PCA,
    scaler: StandardScaler,
    mode_regs: list[Any],
    zone_regs: list[Any],
) -> None:
    """Persist numeric weights in allow_pickle=False .npz and metadata in JSON."""
    n_features = len(scaler.mean_)
    mode_coefs = np.vstack([np.asarray(r.coef_, dtype=np.float64) for r in mode_regs])
    mode_intercepts = np.array([float(r.intercept_) for r in mode_regs], dtype=np.float64)
    mode_alphas = np.array([float(getattr(r, "alpha_", 0.0)) for r in mode_regs], dtype=np.float64)
    mode_sigmas = np.stack(
        [
            np.asarray(r.sigma_, dtype=np.float64) if hasattr(r, "sigma_") else np.zeros((n_features, n_features), dtype=np.float64)
            for r in mode_regs
        ],
        axis=0,
    )

    zone_coefs = np.vstack([np.asarray(r.coef_, dtype=np.float64) for r in zone_regs])
    zone_intercepts = np.array([float(r.intercept_) for r in zone_regs], dtype=np.float64)

    np.savez_compressed(
        npz_path,
        adm_mean=np.asarray(adm_mean, dtype=np.float64),
        pca_components=np.asarray(pca.components_, dtype=np.float64),
        pca_mean=np.asarray(pca.mean_, dtype=np.float64),
        scaler_mean=np.asarray(scaler.mean_, dtype=np.float64),
        scaler_scale=np.asarray(scaler.scale_, dtype=np.float64),
        mode_coefs=mode_coefs,
        mode_intercepts=mode_intercepts,
        mode_alphas=mode_alphas,
        mode_sigmas=mode_sigmas,
        zone_coefs=zone_coefs,
        zone_intercepts=zone_intercepts,
    )
    _manifest_path_for(npz_path).write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def train_ssm_model(
    pairs: list[dict[str, Any]],
    amputation_level: Literal["tt", "tf"],
    tier: Literal["tier1_pca_adm", "tier2_bayesian_ssm"] = "tier1_pca_adm",
    n_components: int = 4,
) -> dict[str, Any]:
    """Train Tier 1 (PCA + ADM) or Tier 2 (Bayesian SSM) on paired canonical UP/RP scans."""
    min_pairs = 5 if tier == "tier1_pca_adm" else 12
    if len(pairs) < min_pairs:
        raise ValueError(f"{tier} requires at least {min_pairs} paired UP/RP scans (currently {len(pairs)}).")

    X_list: list[np.ndarray] = []
    D_list: list[np.ndarray] = []
    W_list: list[float] = []
    zone_keys = list(get_zone_specs(amputation_level).keys())
    Z_targets: list[list[float]] = []

    for item in pairs:
        up = load_mesh(item["up_mesh_path"])
        rp = load_mesh(item["rp_mesh_path"])
        disp = compute_signed_radial_displacement(up, rp)
        feat = encode_clinical_features(item.get("metadata", {}), up)
        X_list.append(feat)
        D_list.append(disp)
        W_list.append(float(item.get("scs_weight", 1.0)))

        zp = item.get("metadata", {}).get("zone_params", {})
        defaults = get_zone_specs(amputation_level)
        Z_targets.append([float(zp.get(k, defaults[k]["default"])) for k in zone_keys])

    X = np.vstack(X_list)
    D = np.vstack(D_list)
    weights = np.array(W_list, dtype=np.float64)
    weights = weights / np.mean(weights)
    Y_zones = np.array(Z_targets, dtype=np.float64)

    adm_mean = np.average(D, axis=0, weights=weights)
    D_centered = D - adm_mean[None, :]

    k_comp = min(n_components, len(pairs) - 1, D.shape[1])
    pca = PCA(n_components=k_comp)
    scores = pca.fit_transform(D_centered)
    explained_ratio = float(np.sum(pca.explained_variance_ratio_))

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    def _fit_regressors(x_tr: np.ndarray, s_tr: np.ndarray, yz_tr: np.ndarray, w_tr: np.ndarray):
        mode_regs = []
        for m in range(s_tr.shape[1]):
            if tier == "tier2_bayesian_ssm":
                reg = BayesianRidge()
                reg.fit(x_tr, s_tr[:, m], sample_weight=w_tr)
            else:
                reg = Ridge(alpha=5.0)
                reg.fit(x_tr, s_tr[:, m], sample_weight=w_tr)
            mode_regs.append(reg)

        zone_regs = []
        for z_i in range(yz_tr.shape[1]):
            z_reg = BayesianRidge() if tier == "tier2_bayesian_ssm" else Ridge(alpha=3.0)
            z_reg.fit(x_tr, yz_tr[:, z_i], sample_weight=w_tr)
            zone_regs.append(z_reg)
        return mode_regs, zone_regs

    n_splits = min(5, len(pairs))
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=42)
    y_cv_pred = np.zeros_like(D)
    for tr_idx, va_idx in kf.split(X):
        adm_cv = np.average(D[tr_idx], axis=0, weights=weights[tr_idx])
        pca_cv = PCA(n_components=min(k_comp, len(tr_idx) - 1))
        s_tr = pca_cv.fit_transform(D[tr_idx] - adm_cv[None, :])
        sc_cv = StandardScaler()
        x_tr_s = sc_cv.fit_transform(X[tr_idx])
        x_va_s = sc_cv.transform(X[va_idx])
        m_regs, _ = _fit_regressors(x_tr_s, s_tr, Y_zones[tr_idx], weights[tr_idx])
        pred_scores = np.column_stack([r.predict(x_va_s) for r in m_regs])
        y_cv_pred[va_idx] = adm_cv[None, :] + pca_cv.inverse_transform(pred_scores)

    cv_metrics = _evaluate_error_metrics(D, y_cv_pred, amputation_level)

    mode_regs, zone_regs = _fit_regressors(X_scaled, scores, Y_zones, weights)
    version = f"{tier.replace('_', '-')}-{amputation_level}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    artifact_path = get_models_dir() / f"{version}.npz"
    manifest = {
        "format": "aip-ssm-npz-v1",
        "amputation_level": amputation_level,
        "tier": tier,
        "version": version,
        "pair_count": len(pairs),
        "n_components": k_comp,
        "explained_variance_ratio": explained_ratio,
        "zone_keys": zone_keys,
        "cv_metrics": cv_metrics,
        "is_bayesian": tier == "tier2_bayesian_ssm",
    }
    _save_ssm_bundle(artifact_path, manifest, adm_mean, pca, scaler, mode_regs, zone_regs)

    return {
        "version": version,
        "tier": tier,
        "amputation_level": amputation_level,
        "pair_count": len(pairs),
        "n_components": k_comp,
        "explained_variance_ratio": round(explained_ratio, 4),
        **cv_metrics,
        "within_manual_repeatability": cv_metrics["cv_p95_mm"] <= MANUAL_REPEATABILITY_95_MM,
        "within_mpt_repeatability": cv_metrics["mpt_p95_mm"] <= MPT_REPEATABILITY_MM,
        "artifact_path": str(artifact_path),
    }


def predict_with_ssm(
    artifact_path: str | Path,
    up_mesh: MeshData,
    case_meta: dict[str, Any],
) -> dict[str, Any]:
    """Predict interpretable zone params + residual PCA displacement field + optional Bayesian uncertainty."""
    npz_path = Path(artifact_path)
    if npz_path.suffix.lower() != ".npz":
        raise ValueError(
            f"Unsupported or insecure model format '{npz_path.suffix}'. Only pickle-free .npz + .json artifacts are permitted."
        )
    manifest_path = _manifest_path_for(npz_path)
    if not npz_path.exists() or not manifest_path.exists():
        raise FileNotFoundError(f"SSM bundle missing (.npz / .json) at {npz_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    with np.load(npz_path, allow_pickle=False) as weights:
        adm_mean = weights["adm_mean"]
        pca_components = weights["pca_components"]
        pca_mean = weights["pca_mean"]
        scaler_mean = weights["scaler_mean"]
        scaler_scale = weights["scaler_scale"]
        mode_coefs = weights["mode_coefs"]
        mode_intercepts = weights["mode_intercepts"]
        mode_alphas = weights["mode_alphas"]
        mode_sigmas = weights["mode_sigmas"]
        zone_coefs = weights["zone_coefs"]
        zone_intercepts = weights["zone_intercepts"]

    level: Literal["tt", "tf"] = manifest["amputation_level"]
    is_bayesian = bool(manifest.get("is_bayesian", manifest.get("tier") == "tier2_bayesian_ssm"))
    feat = encode_clinical_features(case_meta, up_mesh).reshape(1, -1)
    safe_scale = np.where(np.abs(scaler_scale) < 1e-12, 1.0, scaler_scale)
    x_scaled = (feat - scaler_mean.reshape(1, -1)) / safe_scale.reshape(1, -1)

    mode_preds: list[float] = []
    mode_stds: list[float] = []
    for m in range(len(mode_intercepts)):
        mu = float((x_scaled @ mode_coefs[m].reshape(-1, 1))[0, 0] + mode_intercepts[m])
        mode_preds.append(mu)
        if is_bayesian and mode_alphas[m] > 0.0:
            sigma = mode_sigmas[m]
            var = (1.0 / float(mode_alphas[m])) + float((x_scaled @ sigma @ x_scaled.T)[0, 0])
            mode_stds.append(float(np.sqrt(max(var, 0.0))))
        else:
            mode_stds.append(0.35)

    score_vec = np.array(mode_preds, dtype=np.float64).reshape(1, -1)
    full_disp = adm_mean + pca_mean + (score_vec @ pca_components)[0]

    zone_specs = get_zone_specs(level)
    predicted_zones: dict[str, float] = {}
    for idx, k in enumerate(manifest["zone_keys"]):
        raw_val = float((x_scaled @ zone_coefs[idx].reshape(-1, 1))[0, 0] + zone_intercepts[idx])
        lo = float(zone_specs[k]["min"])
        hi = float(zone_specs[k]["max"])
        predicted_zones[k] = round(float(np.clip(raw_val, lo, hi)), 2)

    from app.geometry.rectification import compute_zone_displacement_field

    zone_disp = compute_zone_displacement_field(up_mesh, level, None, predicted_zones)
    residual_disp = np.clip(full_disp - zone_disp, -3.0, 3.0)

    comp_norms = np.linalg.norm(pca_components, axis=1)
    mean_unc = float(np.sqrt(np.sum((np.array(mode_stds) ** 2) * (comp_norms ** 2)) / len(full_disp)))

    return {
        "tier": manifest["tier"],
        "model_version": manifest["version"],
        "zone_params": predicted_zones,
        "alignment_params": get_default_alignment(level),
        "trimline_params": get_default_trimline(level),
        "residual_disp_mm": residual_disp,
        "uncertainty_rmse_mm": round(mean_unc, 3),
        "explained_variance_ratio": round(float(manifest["explained_variance_ratio"]), 4),
    }
