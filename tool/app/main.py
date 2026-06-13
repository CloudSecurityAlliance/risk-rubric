"""RiskRubric V2 — FastAPI application entry point."""

import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from .config import settings
from .database import engine, Base
from . import models  # noqa: F401 — register ORM classes so Base.metadata is populated
from .routers import services, leaderboard, scanners, methodology, submissions, compare

# Create all tables on startup (idempotent — safe on restart)
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="RiskRubric V2 API",
    description=(
        "Consensus AI risk ratings by the Cloud Security Alliance. "
        "Aggregates independent scanner submissions into a consensus leaderboard."
    ),
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS: browser reads only. Partner submission is server-to-server (never
# browser-originated), so POST is deliberately not CORS-enabled.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(services.router)
app.include_router(leaderboard.router)
app.include_router(scanners.router)
app.include_router(methodology.router)
app.include_router(submissions.router)
app.include_router(compare.router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "risk-rubric",
        "version": "2.0.0",
        "port": settings.port,
    }


# Static locations: Docker bakes the site at /app/static (Dockerfile);
# outside Docker fall back to the repo's prototype + docs paths so the
# app runs locally without 500s.
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _first_existing(*candidates: str) -> str | None:
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


_static_index = _first_existing(
    "/app/static/index.html",
    os.path.join(_REPO_ROOT, "prototypes", "a-consensus-registry", "index.html"),
)
_legacy_index = _first_existing(
    "/app/legacy/index.html",
    os.path.join(_REPO_ROOT, "prototypes", "legacy", "index.html"),
)
_downloads_dir = _first_existing(
    "/app/downloads",
    os.path.join(_REPO_ROOT, "docs", "methodology"),
)


@app.get("/")
def index():
    if not _static_index:
        return {"detail": "Site assets not found; API is at /api, docs at /docs."}
    return FileResponse(_static_index)


@app.get("/legacy")
def legacy():
    if not _legacy_index:
        return {"detail": "Legacy page not found."}
    return FileResponse(_legacy_index)


# Static files — mounted last so API routes take precedence
_static_dir = _first_existing("/app/static")
if _static_dir:
    app.mount("/static", StaticFiles(directory=_static_dir), name="static")

# Downloadable methodology artifacts (the two CSA PDFs)
if _downloads_dir:
    app.mount("/downloads", StaticFiles(directory=_downloads_dir), name="downloads")
