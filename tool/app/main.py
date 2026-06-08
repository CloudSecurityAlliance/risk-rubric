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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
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


@app.get("/")
def index():
    return FileResponse("/app/static/index.html")


@app.get("/legacy")
def legacy():
    return FileResponse("/app/legacy/index.html")


# Static files — mounted last so API routes take precedence
_static_dir = "/app/static"
if os.path.isdir(_static_dir):
    app.mount("/static", StaticFiles(directory=_static_dir), name="static")
