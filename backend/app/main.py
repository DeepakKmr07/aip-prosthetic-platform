"""Main FastAPI application entry point for the AiP Prosthetic Socket Platform."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import ensure_env_admin_user, get_current_user
from app.config import CORS_ALLOWED_ORIGINS
from app.database import get_session_factory, init_db
from app.routers import ai_engine, auth, cad_studio, cam_compiler, cases, outcomes, registration
from app.services import cleanup_orphan_mesh_files, seed_initial_clinic_cases


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        seed_initial_clinic_cases(db)
        ensure_env_admin_user(db)
        cleanup_orphan_mesh_files(db)
    yield


app = FastAPI(
    title="AiP — Prosthetic Socket AI & Parametric CAD Platform",
    description="Human-in-the-Loop Clinical Decision Support, Parametric 3D CAD, ISO 10328 CAM Compiler & EU MDR Annex XIII Platform",
    version="1.0.0",
    lifespan=lifespan,
)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@app.middleware("http")
async def apply_security_headers(request: Request, call_next):
    """Attach HTTP security headers across all API and static responses."""
    response = await call_next(request)
    for hdr, val in SECURITY_HEADERS.items():
        response.headers.setdefault(hdr, val)
    return response


# Register CORSMiddleware AFTER custom HTTP middleware so CORS wraps outermost (attaching headers to 401/403 too)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(auth.router)

_protected = [Depends(get_current_user)]
app.include_router(cases.router, dependencies=_protected)
app.include_router(registration.router, dependencies=_protected)
app.include_router(ai_engine.router, dependencies=_protected)
app.include_router(cad_studio.router, dependencies=_protected)
app.include_router(cam_compiler.router, dependencies=_protected)
app.include_router(outcomes.router, dependencies=_protected)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "aip-prosthetic-platform"}


@app.get("/explorer")
def architecture_explorer():
    explorer_path = Path(__file__).resolve().parent.parent.parent / "ai_prosthetic_socket_architecture_explorer.html"
    if not explorer_path.exists():
        raise HTTPException(status_code=404, detail="Architecture explorer file not found.")
    return FileResponse(path=str(explorer_path), media_type="text/html")


# Serve built frontend bundle in production if present
frontend_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")
