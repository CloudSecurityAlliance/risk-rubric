from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from ..database import get_db
from .. import crud
from .services import _consensus_dict

router = APIRouter(prefix="/api/leaderboard", tags=["leaderboard"])


@router.get("")
def leaderboard(
    type: str | None = Query(None),
    sort: str = Query("consensus_score_1000"),
    pillar: str | None = Query(None),
    db: Session = Depends(get_db),
):
    rows = crud.get_leaderboard(db, type, sort, pillar)
    return [
        {
            "service": {
                "id": r.service.id, "type": r.service.type.value,
                "name": r.service.name, "slug": r.service.slug,
                "vendor": r.service.vendor, "version": r.service.version,
                "description": r.service.description,
                "external_ids": r.service.external_ids,
                "is_synthetic": r.service.is_synthetic,
                "created_at": r.service.created_at,
            },
            "consensus_score_1000": r.consensus_score_1000,
            "consensus_grade": r.consensus_grade,
            "consensus_trs": float(r.consensus_trs),
            "confidence_index": r.confidence_index,
            "high_divergence": r.high_divergence,
            "pillar_means": r.pillar_means,
            "pillar_divergence": r.pillar_divergence,
        }
        for r in rows
    ]
