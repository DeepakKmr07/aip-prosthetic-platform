"""Main FastAPI application entry point for the AiP Prosthetic Socket Platform."""

from __future__ import annotations

import base64
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from app.config import CORS_ALLOWED_ORIGINS
from app.database import get_session_factory, init_db
from app.routers import ai_engine, cad_studio, cam_compiler, cases, outcomes, registration
from app.services import cleanup_orphan_mesh_files, seed_initial_clinic_cases


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        seed_initial_clinic_cases(db)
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
async def optional_basic_auth_guard(request: Request, call_next):
    """Enable HTTP Basic Auth when AIP_BASIC_AUTH_USER & AIP_BASIC_AUTH_PASSWORD are configured."""
    req_user = os.environ.get("AIP_BASIC_AUTH_USER", "").strip()
    req_pass = os.environ.get("AIP_BASIC_AUTH_PASSWORD", "").strip()
    if req_user and req_pass and request.url.path != "/api/health" and request.method != "OPTIONS":
        auth = request.headers.get("authorization", "")
        authorized = False
        if auth.lower().startswith("basic "):
            try:
                decoded = base64.b64decode(auth.split(" ", 1)[1]).decode("utf-8", errors="replace")
                u, p = decoded.split(":", 1)
                authorized = secrets.compare_digest(u, req_user) and secrets.compare_digest(p, req_pass)
            except Exception:
                authorized = False
        if not authorized:
            return Response(
                content="Authentication required",
                status_code=401,
                headers={
                    "WWW-Authenticate": 'Basic realm="AiP Clinical Studio"',
                    "Cache-Control": "no-store",
                    **SECURITY_HEADERS,
                },
            )
    response = await call_next(request)
    for hdr, val in SECURITY_HEADERS.items():
        response.headers.setdefault(hdr, val)
    return response


# Register CORSMiddleware AFTER optional_basic_auth_guard so CORS is outermost and attaches headers to 401 responses too
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(cases.router)
app.include_router(registration.router)
app.include_router(ai_engine.router)
app.include_router(cad_studio.router)
app.include_router(cam_compiler.router)
app.include_router(outcomes.router)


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
