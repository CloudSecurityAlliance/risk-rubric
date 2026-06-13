from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from ..database import get_db
from .. import crud
from .services import _to_summary, _sub_dict, _consensus_dict

router = APIRouter(prefix="/api/compare", tags=["compare"])


@router.get("")
def compare(
    ids: str = Query(..., description="Comma-separated service slugs, 2–4"),
    db: Session = Depends(get_db),
):
    slugs = [s.strip() for s in ids.split(",") if s.strip()][:4]
    results = []
    for slug in slugs:
        svc = crud.get_service_by_slug(db, slug)
        if not svc:
            continue
        published = [s for s in svc.submissions if s.status.value == "published"]
        results.append({
            "service": {
                "id": svc.id, "type": svc.type.value, "name": svc.name,
                "slug": svc.slug, "vendor": svc.vendor, "version": svc.version,
                "description": svc.description, "external_ids": svc.external_ids,
                "is_synthetic": svc.is_synthetic, "created_at": svc.created_at,
            },
            "consensus": _consensus_dict(svc.consensus_rating),
            "submissions": [_sub_dict(s) for s in published],
        })
    return results
