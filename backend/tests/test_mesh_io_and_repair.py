"""Tests for STL/OBJ/PLY/.aop/3MF parsing, mesh repair, and slice metrology."""

from __future__ import annotations

import zipfile
from io import BytesIO
from pathlib import Path

import numpy as np

from app.geometry.mesh_io import (
    MeshData,
    parse_aop_text,
    parse_obj_text,
    parse_ply_bytes,
    parse_stl_bytes,
    serialize_3mf_bytes,
    serialize_obj_text,
    serialize_ply_ascii,
    serialize_stl_binary,
)
from app.geometry.mesh_repair import compute_slice_profile, inspect_mesh, repair_mesh
from app.geometry.sample_limbs import generate_sample_limb


def test_stl_obj_ply_roundtrips():
    limb = generate_sample_limb("tt", "L", seed=11)
    qa = inspect_mesh(limb)
    assert qa["is_watertight"] is True
    assert qa["boundary_edges"] == 0
    assert qa["non_manifold_edges"] == 0
    assert qa["volume_ml"] > 400.0

    # Binary STL roundtrip
    stl_bytes = serialize_stl_binary(limb)
    from_stl = parse_stl_bytes(stl_bytes)
    assert inspect_mesh(from_stl)["is_watertight"] is True
    assert len(from_stl.faces) == len(limb.faces)

    # OBJ roundtrip
    obj_text = serialize_obj_text(limb)
    from_obj = parse_obj_text(obj_text)
    assert inspect_mesh(from_obj)["is_watertight"] is True

    # PLY roundtrip
    ply_bytes = serialize_ply_ascii(limb).encode("utf-8")
    from_ply = parse_ply_bytes(ply_bytes)
    assert inspect_mesh(from_ply)["is_watertight"] is True


def test_aop_parser_and_3mf_packager():
    # Generate synthetic AAOP contour text
    thetas = np.linspace(0, 2 * np.pi, 36, endpoint=False)
    lines = ["AAOP1 CONTOUR"]
    for z in np.linspace(10.0, 180.0, 12):
        r = 35.0 + 0.1 * z
        for th in thetas:
            lines.append(f"{r * np.cos(th):.3f} {r * np.sin(th):.3f} {z:.3f}")
    aop_mesh = parse_aop_text("\n".join(lines))
    qa = inspect_mesh(aop_mesh)
    assert qa["is_watertight"] is True
    assert qa["volume_ml"] > 500.0

    # Verify 3MF ZIP archive structure
    raw_3mf = serialize_3mf_bytes(aop_mesh, part_name="TestSocket")
    with zipfile.ZipFile(BytesIO(raw_3mf), "r") as zf:
        names = set(zf.namelist())
        assert "[Content_Types].xml" in names
        assert "_rels/.rels" in names
        assert "3D/3dmodel.model" in names
        model_xml = zf.read("3D/3dmodel.model").decode("utf-8")
        assert 'unit="millimeter"' in model_xml
        assert "<triangle " in model_xml


def test_mesh_repair_scales_meters_caps_open_rim_and_fixes_winding():
    limb = generate_sample_limb("tf", "R", seed=5)
    # Corrupt: scale to meters, remove proximal cap faces, invert face winding
    open_verts = limb.vertices / 1000.0
    # Drop last 120 faces (proximal cap) and flip winding
    open_faces = limb.faces[:-120][:, [0, 2, 1]]
    corrupt = MeshData(vertices=open_verts, faces=open_faces)

    pre_qa = inspect_mesh(corrupt)
    assert pre_qa["is_watertight"] is False
    assert pre_qa["boundary_edges"] > 0

    repaired, post_qa = repair_mesh(corrupt, auto_scale_meters=True, cap_holes=True)
    assert post_qa["is_watertight"] is True
    assert post_qa["signed_volume_ml"] > 500.0
    assert len(post_qa["repair_actions"]) >= 2

    slices = compute_slice_profile(repaired, n_slices=8)
    assert len(slices) >= 6
    assert all(s["perimeter_mm"] > 100.0 for s in slices)
