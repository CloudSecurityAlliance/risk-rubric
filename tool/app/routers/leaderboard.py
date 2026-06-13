from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import ScanSubmission, Scanner
from .. import crud

router = APIRouter(prefix="/api/leaderboard", tags=["leaderboard"])


@router.get("")
def leaderboard(
    type: str | None = Query(None),
    sort: str = Query("consensus_score_1000"),
    pillar: str | None = Query(None),
    db: Session = Depends(get_db),
):
    rows = crud.get_leaderboard(db, type, sort, pillar)

    # Resolve contributing scanners per row so partner attribution travels
    # with every consensus number (concept paper §7.3 display rules).
    all_sub_ids = {
        sid for r in rows for sid in (r.contributing_submission_ids or [])
    }
    scanner_by_sub: dict[str, dict] = {}
    if all_sub_ids:
        pairs = (
            db.query(ScanSubmission.id, Scanner.slug, Scanner.org_name, Scanner.logo_url)
            .join(Scanner, ScanSubmission.scanner_id == Scanner.id)
            .filter(ScanSubmission.id.in_(all_sub_ids))
            .all()
        )
        scanner_by_sub = {
            sub_id: {"slug": slug, "org_name": org, "logo_url": logo}
            for sub_id, slug, org, logo in pairs
        }

    def _contributors(r):
        seen, out = set(), []
        for sid in r.contributing_submission_ids or []:
            sc = scanner_by_sub.get(sid)
            if sc and sc["slug"] not in seen:
                seen.add(sc["slug"])
                out.append(sc)
        return out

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
            "contributing_scanners": _contributors(r),
        }
        for r in rows
    ]
