"""Bounded streaming upload and mesh complexity guards (SEC-04 DoS protection)."""

from __future__ import annotations

from fastapi import HTTPException, UploadFile

from app.config import MAX_MESH_FACES, MAX_MESH_VERTICES, MAX_UPLOAD_BYTES
from app.geometry.mesh_io import MeshData


async def read_upload_bounded(
    upload: UploadFile,
    max_bytes: int = MAX_UPLOAD_BYTES,
    chunk_size: int = 1024 * 1024,
) -> bytes:
    """Read an UploadFile incrementally and abort with HTTP 413 if it exceeds max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded file exceeds maximum allowed size ({max_bytes // (1024 * 1024)} MB).",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def validate_mesh_budget(
    mesh: MeshData,
    max_vertices: int = MAX_MESH_VERTICES,
    max_faces: int = MAX_MESH_FACES,
) -> None:
    """Reject degenerate or maliciously huge meshes exceeding vertex/face ceilings."""
    v_cnt = len(mesh.vertices)
    f_cnt = len(mesh.faces)
    if v_cnt < 4 or f_cnt < 4:
        raise HTTPException(status_code=400, detail="Mesh contains too few vertices or faces to represent a valid 3D surface.")
    if v_cnt > max_vertices or f_cnt > max_faces:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Mesh complexity ({v_cnt:,} vertices / {f_cnt:,} faces) exceeds safety limit "
                f"({max_vertices:,} vertices / {max_faces:,} faces). Decimate mesh before uploading."
            ),
        )
