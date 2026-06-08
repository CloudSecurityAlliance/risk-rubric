import json
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from ..database import get_db
from ..config import settings
from ..models import MethodologyVersion
from .. import crud

router = APIRouter(prefix="/api/methodology", tags=["methodology"])


@router.get("/current")
def methodology_current(db: Session = Depends(get_db)):
    mv = crud.get_current_methodology(db)
    if not mv:
        raise HTTPException(status_code=404, detail="No methodology version found")
    return {
        "id": mv.id,
        "semver": mv.semver,
        "released_at": mv.released_at,
        "pillar_weights": mv.pillar_weights,
        "alpha_by_service_type": mv.alpha_by_service_type,
        "saturation_enabled": mv.saturation_enabled,
        "k": float(mv.k) if mv.k else None,
        "indicator_schema_ref": mv.indicator_schema_ref,
        "notes": mv.notes,
    }


@router.get("/versions")
def methodology_versions(db: Session = Depends(get_db)):
    versions = (
        db.query(MethodologyVersion)
        .order_by(MethodologyVersion.released_at.desc())
        .all()
    )
    return [
        {
            "id": mv.id,
            "semver": mv.semver,
            "released_at": mv.released_at,
            "pillar_weights": mv.pillar_weights,
            "notes": mv.notes,
        }
        for mv in versions
    ]


@router.get("/schema.json")
def methodology_schema():
    schema_path = Path(settings.methodology_schema_path)
    if not schema_path.exists():
        # Fallback: look relative to this file
        schema_path = Path(__file__).parent.parent.parent.parent / "methodology.schema.json"
    if not schema_path.exists():
        raise HTTPException(status_code=404, detail="methodology.schema.json not found")
    return JSONResponse(content=json.loads(schema_path.read_text()))
