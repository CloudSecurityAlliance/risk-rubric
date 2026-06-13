from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from ..database import get_db
from ..schemas import ServiceSummaryOut, ServiceDetailOut, ConsensusRatingOut, ScanSubmissionOut, ScannerOut
from .. import crud

router = APIRouter(prefix="/api/services", tags=["services"])


@router.get("", response_model=list[ServiceSummaryOut])
def list_services(
    type: str | None = Query(None),
    grade: str | None = Query(None),
    min_confidence: int | None = Query(None),
    q: str | None = Query(None),
    db: Session = Depends(get_db),
):
    services = crud.get_services(db, type, grade, min_confidence, q)
    return [_to_summary(s) for s in services]


@router.get("/{slug}", response_model=ServiceDetailOut)
def get_service(slug: str, db: Session = Depends(get_db)):
    svc = crud.get_service_by_slug(db, slug)
    if not svc:
        raise HTTPException(status_code=404, detail="Service not found")
    return _to_detail(svc)


def _to_summary(svc):
    d = {
        "id": svc.id, "type": svc.type.value, "name": svc.name, "slug": svc.slug,
        "vendor": svc.vendor, "version": svc.version, "description": svc.description,
        "external_ids": svc.external_ids, "is_synthetic": svc.is_synthetic,
        "created_at": svc.created_at,
        "consensus": _consensus_dict(svc.consensus_rating),
    }
    return d


def _to_detail(svc):
    published = [s for s in svc.submissions if s.status.value == "published"]
    return {
        **_to_summary(svc),
        "submissions": [_sub_dict(s) for s in published],
    }


def _consensus_dict(c):
    if not c:
        return None
    return {
        "service_id": c.service_id,
        "methodology_version_id": c.methodology_version_id,
        "computed_at": c.computed_at,
        "confidence_index": c.confidence_index,
        "confidence_norm": c.confidence_norm,
        "consensus_trs": float(c.consensus_trs),
        "consensus_score_1000": c.consensus_score_1000,
        "consensus_grade": c.consensus_grade,
        "pillar_means": c.pillar_means,
        "pillar_divergence": c.pillar_divergence,
        "high_divergence": c.high_divergence,
        "contributing_submission_ids": c.contributing_submission_ids,
    }


def _sub_dict(s):
    scanner = None
    if s.scanner:
        scanner = {
            "id": s.scanner.id, "slug": s.scanner.slug,
            "org_name": s.scanner.org_name, "display_name": s.scanner.display_name,
            "homepage_url": s.scanner.homepage_url, "logo_url": s.scanner.logo_url,
            "covered_service_types": s.scanner.covered_service_types,
            "conformance_status": s.scanner.conformance_status.value,
            "methodology_version": s.scanner.methodology_version,
            "contact": s.scanner.contact, "created_at": s.scanner.created_at,
        }
    return {
        "id": s.id, "scanner_id": s.scanner_id, "service_id": s.service_id,
        "methodology_version_id": s.methodology_version_id,
        "submitted_at": s.submitted_at, "status": s.status.value,
        "trs": float(s.trs) if s.trs is not None else None,
        "score_1000": s.score_1000, "grade": s.grade,
        "pillar_scores": s.pillar_scores, "coi_disclosed": s.coi_disclosed,
        "coi_note": s.coi_note, "evidence_uri": s.evidence_uri,
        "reproducibility_runs": s.reproducibility_runs, "is_synthetic": s.is_synthetic,
        "validation_errors": s.validation_errors,
        "validation_warnings": s.validation_warnings,
        "published_at": s.published_at,
        "idempotency_key": s.idempotency_key,
        "scan_started_at": s.scan_started_at,
        "scan_completed_at": s.scan_completed_at,
        "native_categories": s.native_categories,
        "category_mapping_version": s.category_mapping_version,
        "engine_version": s.engine_version,
        "scanner": scanner,
    }
