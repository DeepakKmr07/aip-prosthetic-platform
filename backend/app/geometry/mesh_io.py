"""Native 3D mesh parsers and exporters: STL (ASCII/Binary), OBJ, PLY, .aop, and 3MF."""

from __future__ import annotations

import io
import json
import struct
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import numpy as np

from app.config import MAX_MESH_FACES, MAX_MESH_VERTICES


@dataclass
class MeshData:
    """In-memory triangle mesh representation in millimeters."""

    vertices: np.ndarray  # shape (N, 3), float64
    faces: np.ndarray     # shape (M, 3), int64
    metadata: dict[str, Any] = field(default_factory=dict)

    def copy(self) -> MeshData:
        return MeshData(
            vertices=self.vertices.copy(),
            faces=self.faces.copy(),
            metadata=dict(self.metadata),
        )


def _ensure_valid_topology(verts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Validate finite coordinates, positive face indices, and complexity ceilings."""
    if len(verts) < 4 or len(faces) < 4:
        raise ValueError("Mesh contains too few vertices or faces.")
    if len(verts) > MAX_MESH_VERTICES or len(faces) > MAX_MESH_FACES:
        raise ValueError(
            f"Mesh complexity ({len(verts):,} vertices / {len(faces):,} faces) exceeds ceiling "
            f"({MAX_MESH_VERTICES:,} vertices / {MAX_MESH_FACES:,} faces)."
        )
    if not np.all(np.isfinite(verts)):
        raise ValueError("Mesh contains non-finite (NaN or Inf) coordinates.")
    if np.min(faces) < 0 or np.max(faces) >= len(verts):
        raise ValueError("Mesh contains out-of-bounds face vertex indices.")
    return verts, faces


def weld_vertices(vertices: np.ndarray, faces: np.ndarray, tol: float = 1e-4) -> tuple[np.ndarray, np.ndarray]:
    """Deduplicate coincident vertices within `tol` mm and remap face indices."""
    if len(vertices) == 0 or len(faces) == 0:
        return vertices.astype(np.float64), faces.astype(np.int64)
    quantized = np.round(vertices / tol).astype(np.int64)
    _, unique_idx, inverse = np.unique(quantized, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(unique_idx)
    inv_order = np.empty_like(order)
    inv_order[order] = np.arange(len(order))
    new_vertices = vertices[unique_idx[order]].astype(np.float64)
    new_faces = inv_order[inverse[faces]].astype(np.int64)
    valid = (new_faces[:, 0] != new_faces[:, 1]) & (new_faces[:, 1] != new_faces[:, 2]) & (new_faces[:, 0] != new_faces[:, 2])
    return new_vertices, new_faces[valid]


def compute_vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    """Compute area-weighted unit vertex normals."""
    normals = np.zeros_like(vertices, dtype=np.float64)
    if len(faces) == 0:
        return normals
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(normals, faces[:, 0], fn)
    np.add.at(normals, faces[:, 1], fn)
    np.add.at(normals, faces[:, 2], fn)
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    norms = np.where(norms > 1e-12, norms, 1.0)
    return normals / norms


def load_mesh(path: str | Path) -> MeshData:
    """Load an STL, OBJ, PLY, or .aop mesh file from disk."""
    p = Path(path)
    suffix = p.suffix.lower()
    raw = p.read_bytes()
    if suffix == ".stl":
        return parse_stl_bytes(raw)
    if suffix == ".obj":
        return parse_obj_text(raw.decode("utf-8", errors="replace"))
    if suffix == ".ply":
        return parse_ply_bytes(raw)
    if suffix == ".aop":
        return parse_aop_text(raw.decode("utf-8", errors="replace"))
    raise ValueError(f"Unsupported mesh file format: {suffix}")


def save_mesh(mesh: MeshData, path: str | Path) -> Path:
    """Save a MeshData object to .stl, .obj, .ply, or .3mf based on suffix."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    suffix = p.suffix.lower()
    if suffix == ".stl":
        p.write_bytes(serialize_stl_binary(mesh))
    elif suffix == ".obj":
        p.write_text(serialize_obj_text(mesh), encoding="utf-8")
    elif suffix == ".ply":
        p.write_text(serialize_ply_ascii(mesh), encoding="utf-8")
    elif suffix == ".3mf":
        p.write_bytes(serialize_3mf_bytes(mesh))
    else:
        raise ValueError(f"Unsupported export format: {suffix}")
    return p


def parse_stl_bytes(data: bytes) -> MeshData:
    """Parse either binary or ASCII STL bytes."""
    if len(data) >= 84:
        tri_count = struct.unpack("<I", data[80:84])[0]
        expected_size = 84 + tri_count * 50
        if expected_size == len(data) and not data[:80].lstrip().startswith(b"solid"):
            return _parse_binary_stl(data, tri_count)
        if expected_size == len(data):
            # Some binary writers start header with 'solid'; verify size match
            try:
                return _parse_binary_stl(data, tri_count)
            except Exception:
                pass
    text = data.decode("utf-8", errors="replace")
    if "facet normal" in text and "vertex" in text:
        return _parse_ascii_stl(text)
    if len(data) >= 84:
        tri_count = struct.unpack("<I", data[80:84])[0]
        if 84 + tri_count * 50 <= len(data):
            return _parse_binary_stl(data, tri_count)
    raise ValueError("Unable to parse STL data as binary or ASCII STL.")


def _parse_binary_stl(data: bytes, tri_count: int) -> MeshData:
    if tri_count <= 0 or tri_count > MAX_MESH_FACES:
        raise ValueError(f"Binary STL triangle count ({tri_count:,}) exceeds safe limit ({MAX_MESH_FACES:,}).")
    if 84 + tri_count * 50 > len(data):
        raise ValueError("Truncated binary STL buffer.")
    dt = np.dtype([
        ("normal", "<f4", (3,)),
        ("v0", "<f4", (3,)),
        ("v1", "<f4", (3,)),
        ("v2", "<f4", (3,)),
        ("attr", "<u2"),
    ])
    records = np.frombuffer(data, dtype=dt, count=tri_count, offset=84)
    tris = np.stack([records["v0"], records["v1"], records["v2"]], axis=1).reshape(-1, 3).astype(np.float64)
    if not np.all(np.isfinite(tris)):
        raise ValueError("Binary STL contains non-finite coordinates.")
    faces = np.arange(len(tris), dtype=np.int64).reshape(-1, 3)
    verts, welded_faces = weld_vertices(tris, faces, tol=1e-4)
    verts, welded_faces = _ensure_valid_topology(verts, welded_faces)
    return MeshData(vertices=verts, faces=welded_faces, metadata={"source_format": "stl_binary"})


def _parse_ascii_stl(text: str) -> MeshData:
    pts: list[list[float]] = []
    max_pts = MAX_MESH_FACES * 3
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("vertex "):
            parts = stripped.split()
            if len(parts) >= 4:
                pts.append([float(parts[1]), float(parts[2]), float(parts[3])])
                if len(pts) > max_pts:
                    raise ValueError(f"ASCII STL exceeds maximum allowed triangles ({MAX_MESH_FACES:,}).")
    if len(pts) < 3 or len(pts) % 3 != 0:
        raise ValueError("Invalid ASCII STL vertex count.")
    tris = np.array(pts, dtype=np.float64)
    if not np.all(np.isfinite(tris)):
        raise ValueError("ASCII STL contains non-finite coordinates.")
    faces = np.arange(len(tris), dtype=np.int64).reshape(-1, 3)
    verts, welded_faces = weld_vertices(tris, faces, tol=1e-4)
    verts, welded_faces = _ensure_valid_topology(verts, welded_faces)
    return MeshData(vertices=verts, faces=welded_faces, metadata={"source_format": "stl_ascii"})


def serialize_stl_binary(mesh: MeshData, header_text: str = "AiP Prosthetic Socket Platform STL") -> bytes:
    """Serialize MeshData into compact binary STL bytes."""
    verts = mesh.vertices
    faces = mesh.faces
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(fn, axis=1, keepdims=True)
    fn = np.where(norms > 1e-12, fn / np.where(norms > 1e-12, norms, 1.0), 0.0)

    dt = np.dtype([
        ("normal", "<f4", (3,)),
        ("v0", "<f4", (3,)),
        ("v1", "<f4", (3,)),
        ("v2", "<f4", (3,)),
        ("attr", "<u2"),
    ])
    records = np.zeros(len(faces), dtype=dt)
    records["normal"] = fn.astype(np.float32)
    records["v0"] = v0.astype(np.float32)
    records["v1"] = v1.astype(np.float32)
    records["v2"] = v2.astype(np.float32)

    header = header_text.encode("ascii", errors="ignore")[:80].ljust(80, b"\x00")
    return header + struct.pack("<I", len(faces)) + records.tobytes()


def parse_obj_text(text: str) -> MeshData:
    """Parse Wavefront OBJ vertices and triangulate polygon faces."""
    verts: list[list[float]] = []
    faces: list[list[int]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("v "):
            parts = line.split()
            if len(verts) >= MAX_MESH_VERTICES:
                raise ValueError(f"OBJ vertex count exceeds limit ({MAX_MESH_VERTICES:,}).")
            verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
        elif line.startswith("f "):
            tokens = line.split()[1:]
            if len(tokens) < 3 or len(tokens) > 32:
                raise ValueError("Invalid OBJ face polygon size.")
            idxs = []
            for tok in tokens:
                idx = int(tok.split("/")[0])
                norm_idx = idx - 1 if idx > 0 else len(verts) + idx
                if norm_idx < 0 or norm_idx >= len(verts):
                    raise ValueError("OBJ face references out-of-range vertex index.")
                idxs.append(norm_idx)
            for k in range(1, len(idxs) - 1):
                if len(faces) >= MAX_MESH_FACES:
                    raise ValueError(f"OBJ face count exceeds limit ({MAX_MESH_FACES:,}).")
                faces.append([idxs[0], idxs[k], idxs[k + 1]])
    if not verts or not faces:
        raise ValueError("OBJ file contains no valid geometry.")
    v_arr, f_arr = _ensure_valid_topology(np.array(verts, dtype=np.float64), np.array(faces, dtype=np.int64))
    return MeshData(
        vertices=v_arr,
        faces=f_arr,
        metadata={"source_format": "obj"},
    )


def serialize_obj_text(mesh: MeshData) -> str:
    """Serialize MeshData as Wavefront OBJ text."""
    lines = ["# AiP Prosthetic Socket Platform OBJ"]
    for v in mesh.vertices:
        lines.append(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
    for f in mesh.faces:
        lines.append(f"f {f[0] + 1} {f[1] + 1} {f[2] + 1}")
    return "\n".join(lines) + "\n"


def parse_ply_bytes(data: bytes) -> MeshData:
    """Parse ASCII or binary little-endian PLY polygon mesh."""
    end_marker = b"end_header\n"
    idx = data.find(end_marker)
    if idx == -1:
        end_marker = b"end_header\r\n"
        idx = data.find(end_marker)
    if idx == -1:
        raise ValueError("Missing PLY end_header marker.")

    header = data[:idx].decode("ascii", errors="replace")
    body = data[idx + len(end_marker) :]

    fmt = "ascii"
    n_verts = 0
    n_faces = 0
    vertex_props: list[tuple[str, str]] = []
    current_element = None
    extra_meta: dict[str, Any] = {}

    for line in header.splitlines():
        s = line.strip()
        if s.startswith("comment aip_meta "):
            try:
                extra_meta = json.loads(s[len("comment aip_meta ") :])
            except Exception:
                pass
            continue
        parts = s.split()
        if not parts:
            continue
        if parts[0] == "format":
            fmt = parts[1]
        elif parts[0] == "element":
            current_element = parts[1]
            if current_element == "vertex":
                n_verts = int(parts[2])
            elif current_element == "face":
                n_faces = int(parts[2])
        elif parts[0] == "property" and current_element == "vertex":
            if parts[1] != "list":
                vertex_props.append((parts[1], parts[2]))

    if n_verts <= 0 or n_verts > MAX_MESH_VERTICES or n_faces <= 0 or n_faces > MAX_MESH_FACES:
        raise ValueError(
            f"PLY element counts ({n_verts:,} vertices / {n_faces:,} faces) exceed safe limits "
            f"({MAX_MESH_VERTICES:,} vertices / {MAX_MESH_FACES:,} faces)."
        )

    if fmt == "ascii":
        lines = body.decode("utf-8", errors="replace").splitlines()
        if len(lines) < n_verts + n_faces:
            raise ValueError("Truncated ASCII PLY body.")
        verts = []
        for i in range(n_verts):
            vals = lines[i].split()
            verts.append([float(vals[0]), float(vals[1]), float(vals[2])])
        faces = []
        for i in range(n_verts, min(len(lines), n_verts + n_faces)):
            vals = [int(x) for x in lines[i].split()]
            cnt = vals[0]
            if cnt < 3 or cnt > 32 or len(vals) < 1 + cnt:
                raise ValueError("Invalid ASCII PLY polygon face definition.")
            poly = vals[1 : 1 + cnt]
            for k in range(1, len(poly) - 1):
                if len(faces) >= MAX_MESH_FACES:
                    raise ValueError("PLY triangulated face count exceeds limit.")
                faces.append([poly[0], poly[k], poly[k + 1]])
        v_arr, f_arr = _ensure_valid_topology(np.array(verts, dtype=np.float64), np.array(faces, dtype=np.int64))
        return MeshData(
            vertices=v_arr,
            faces=f_arr,
            metadata={**extra_meta, "source_format": "ply_ascii"},
        )

    if fmt == "binary_little_endian":
        type_map = {
            "float": "<f4",
            "float32": "<f4",
            "double": "<f8",
            "float64": "<f8",
            "uchar": "<u1",
            "uint8": "<u1",
            "char": "<i1",
            "int8": "<i1",
            "short": "<i2",
            "int16": "<i2",
            "ushort": "<u2",
            "uint16": "<u2",
            "int": "<i4",
            "int32": "<i4",
            "uint": "<u4",
            "uint32": "<u4",
        }
        v_dtype = np.dtype([(name, type_map[ptype]) for ptype, name in vertex_props])
        v_bytes = n_verts * v_dtype.itemsize
        if v_bytes > len(body):
            raise ValueError("Truncated binary PLY vertex buffer.")
        v_rec = np.frombuffer(body[:v_bytes], dtype=v_dtype, count=n_verts)
        verts = np.column_stack([v_rec["x"], v_rec["y"], v_rec["z"]]).astype(np.float64)
        offset = v_bytes
        faces = []
        body_len = len(body)
        for _ in range(n_faces):
            if offset >= body_len:
                raise ValueError("Truncated binary PLY face buffer.")
            cnt = body[offset]
            offset += 1
            if cnt < 3 or cnt > 32 or offset + 4 * cnt > body_len:
                raise ValueError("Invalid or truncated binary PLY face record.")
            poly = struct.unpack_from(f"<{cnt}i", body, offset)
            offset += 4 * cnt
            for k in range(1, cnt - 1):
                if len(faces) >= MAX_MESH_FACES:
                    raise ValueError("PLY triangulated face count exceeds limit.")
                faces.append([poly[0], poly[k], poly[k + 1]])
        v_arr, f_arr = _ensure_valid_topology(verts, np.array(faces, dtype=np.int64))
        return MeshData(
            vertices=v_arr,
            faces=f_arr,
            metadata={"source_format": "ply_binary"},
        )
    raise ValueError(f"Unsupported PLY format: {fmt}")


def serialize_ply_ascii(mesh: MeshData) -> str:
    """Serialize MeshData as ASCII PLY preserving exact vertex index order and metadata."""
    lines = [
        "ply",
        "format ascii 1.0",
    ]
    if mesh.metadata:
        try:
            lines.append(f"comment aip_meta {json.dumps(mesh.metadata, separators=(',', ':'))}")
        except Exception:
            pass
    lines.extend([
        f"element vertex {len(mesh.vertices)}",
        "property double x",
        "property double y",
        "property double z",
        f"element face {len(mesh.faces)}",
        "property list uchar int vertex_indices",
        "end_header",
    ])
    for v in mesh.vertices:
        lines.append(f"{v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
    for f in mesh.faces:
        lines.append(f"3 {f[0]} {f[1]} {f[2]}")
    return "\n".join(lines) + "\n"


def parse_aop_text(text: str) -> MeshData:
    """Parse AAOP / OMEGA-style .aop contour or JSON scan file into a closed surface mesh.

    Supports either JSON contour rings (`{"rings": [[[x,y,z], ...], ...]}`) or
    AAOP1 ASCII contour slice text blocks (`SLICE z` / `x y z` triplets).
    """
    stripped = text.strip()
    rings: list[np.ndarray] = []
    meta: dict[str, Any] = {"source_format": "aop"}

    if stripped.startswith("{"):
        payload = json.loads(stripped)
        if "vertices" in payload and "faces" in payload:
            v_arr, f_arr = _ensure_valid_topology(
                np.array(payload["vertices"], dtype=np.float64),
                np.array(payload["faces"], dtype=np.int64),
            )
            return MeshData(
                vertices=v_arr,
                faces=f_arr,
                metadata=meta,
            )
        for ring in payload.get("rings", []):
            arr = np.array(ring, dtype=np.float64)
            if len(arr) >= 6:
                rings.append(arr)
        if "clinical" in payload:
            meta["clinical"] = payload["clinical"]
    else:
        grouped: dict[float, list[list[float]]] = {}
        for line in stripped.splitlines():
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("AAOP"):
                continue
            parts = s.replace(",", " ").split()
            nums: list[float] = []
            for p in parts:
                try:
                    nums.append(float(p))
                except ValueError:
                    pass
            if len(nums) >= 3:
                z_key = round(nums[2], 2)
                grouped.setdefault(z_key, []).append(nums[:3])
        for z_key in sorted(grouped.keys()):
            pts = np.array(grouped[z_key], dtype=np.float64)
            if len(pts) >= 6:
                cx, cy = np.mean(pts[:, 0]), np.mean(pts[:, 1])
                ang = np.arctan2(pts[:, 1] - cy, pts[:, 0] - cx)
                rings.append(pts[np.argsort(ang)])

    if len(rings) < 3:
        raise ValueError("AOP file does not contain enough contour slices to build a 3D mesh.")

    # Resample each ring to uniform angular sample count so lofting is watertight
    n_theta = len(rings[0])
    resampled: list[np.ndarray] = []
    angles_target = np.linspace(0.0, 2.0 * np.pi, n_theta, endpoint=False)
    for ring in rings:
        cx, cy = np.mean(ring[:, 0]), np.mean(ring[:, 1])
        z_mean = float(np.mean(ring[:, 2]))
        ang = np.mod(np.arctan2(ring[:, 1] - cy, ring[:, 0] - cx), 2.0 * np.pi)
        order = np.argsort(ang)
        ang_s = ang[order]
        r_s = np.hypot(ring[order, 0] - cx, ring[order, 1] - cy)
        ang_ext = np.concatenate([ang_s - 2 * np.pi, ang_s, ang_s + 2 * np.pi])
        r_ext = np.concatenate([r_s, r_s, r_s])
        r_interp = np.interp(angles_target, ang_ext, r_ext)
        xs = cx + r_interp * np.cos(angles_target)
        ys = cy + r_interp * np.sin(angles_target)
        zs = np.full(n_theta, z_mean)
        resampled.append(np.column_stack([xs, ys, zs]))

    return loft_rings_to_closed_mesh(resampled, metadata=meta)


def loft_rings_to_closed_mesh(rings: list[np.ndarray], metadata: dict[str, Any] | None = None) -> MeshData:
    """Loft ordered contour rings (distal -> proximal) into a closed watertight triangle mesh."""
    n_rings = len(rings)
    n_theta = len(rings[0])
    verts = np.vstack(rings)
    distal_pole = np.mean(rings[0], axis=0) - np.array([0.0, 0.0, 2.5])
    prox_pole = np.mean(rings[-1], axis=0)
    distal_idx = len(verts)
    prox_idx = len(verts) + 1
    verts = np.vstack([verts, distal_pole[None, :], prox_pole[None, :]])

    faces: list[list[int]] = []
    for j in range(n_theta):
        jn = (j + 1) % n_theta
        faces.append([distal_idx, jn, j])

    for i in range(n_rings - 1):
        b0 = i * n_theta
        b1 = (i + 1) * n_theta
        for j in range(n_theta):
            jn = (j + 1) % n_theta
            faces.append([b0 + j, b0 + jn, b1 + jn])
            faces.append([b0 + j, b1 + jn, b1 + j])

    top_base = (n_rings - 1) * n_theta
    for j in range(n_theta):
        jn = (j + 1) % n_theta
        faces.append([top_base + j, top_base + jn, prox_idx])

    return MeshData(
        vertices=verts.astype(np.float64),
        faces=np.array(faces, dtype=np.int64),
        metadata=metadata or {},
    )


def serialize_3mf_bytes(mesh: MeshData, part_name: str = "Prosthetic Socket", metadata_extra: dict[str, str] | None = None) -> bytes:
    """Package MeshData into a valid OPC/3MF manufacturing archive (millimeter units)."""
    verts = mesh.vertices
    faces = mesh.faces

    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        "</Types>\n"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n'
        "</Relationships>\n"
    )

    meta_tags = [f'  <metadata name="Title">{escape(part_name)}</metadata>']
    meta_tags.append('  <metadata name="Application">AiP Prosthetic Socket Platform</metadata>')
    meta_tags.append('  <metadata name="Copyright">© 2026 Deepak Kumar</metadata>')
    for k, v in (metadata_extra or {}).items():
        meta_tags.append(f'  <metadata name="{escape(str(k))}">{escape(str(v))}</metadata>')

    v_lines = "\n".join(
        f'          <vertex x="{v[0]:.4f}" y="{v[1]:.4f}" z="{v[2]:.4f}"/>'
        for v in verts
    )
    t_lines = "\n".join(
        f'          <triangle v1="{f[0]}" v2="{f[1]}" v3="{f[2]}"/>'
        for f in faces
    )
    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
        + "\n".join(meta_tags)
        + "\n  <resources>\n"
        + f'    <object id="1" type="model" name="{escape(part_name)}">\n'
        + "      <mesh>\n"
        + "        <vertices>\n"
        + v_lines
        + "\n        </vertices>\n"
        + "        <triangles>\n"
        + t_lines
        + "\n        </triangles>\n"
        + "      </mesh>\n"
        + "    </object>\n"
        + "  </resources>\n"
        + "  <build>\n"
        + '    <item objectid="1"/>\n'
        + "  </build>\n"
        + "</model>\n"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", model_xml)
    return buf.getvalue()


def mesh_to_json_payload(mesh: MeshData, scalars_mm: np.ndarray | None = None) -> dict[str, Any]:
    """Convert MeshData to a compact JSON payload for Three.js WebGL rendering."""
    normals = compute_vertex_normals(mesh.vertices, mesh.faces)
    payload: dict[str, Any] = {
        "vertex_count": int(len(mesh.vertices)),
        "face_count": int(len(mesh.faces)),
        "vertices": np.round(mesh.vertices, 3).ravel().tolist(),
        "normals": np.round(normals, 4).ravel().tolist(),
        "indices": mesh.faces.astype(int).ravel().tolist(),
    }
    if scalars_mm is not None:
        payload["scalars_mm"] = np.round(scalars_mm, 3).tolist()
    return payload
