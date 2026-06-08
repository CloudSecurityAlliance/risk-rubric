from fastapi import APIRouter, Depends, HTTPException, Body, Query
from sqlalchemy.orm import Session
from ..database import get_db
from ..schemas import ScanSubmissionCreate
from ..auth import get_scanner_from_key, verify_admin
from ..models import Scanner
from .. import crud
from .services import _sub_dict

router = APIRouter(tags=["submissions"])


@router.post("/api/submissions", status_code=201)
def create_submission(
    payload: ScanSubmissionCreate,
    db: Session = Depends(get_db),
    scanner: Scanner = Depends(get_scanner_from_key),
):
    """Ingest a scan submission from a conformant scanner partner."""
    sub = crud.create_submission(db, scanner, payload.model_dump(), actor=scanner.slug)
    return _sub_dict(sub)


# ---------------------------------------------------------------------------
# Admin: status transitions
# ---------------------------------------------------------------------------

@router.post("/api/admin/submissions/{submission_id}/validate")
def admin_validate(
    submission_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    try:
        sub = crud.validate_submission(db, submission_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _sub_dict(sub)


@router.post("/api/admin/submissions/{submission_id}/publish")
def admin_publish(
    submission_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Publish a validated submission. Triggers consensus recomputation."""
    try:
        sub = crud.publish_submission(db, submission_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _sub_dict(sub)


@router.post("/api/admin/submissions/{submission_id}/reject")
def admin_reject(
    submission_id: str,
    reason: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    try:
        sub = crud.reject_submission(db, submission_id, reason)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _sub_dict(sub)


@router.post("/api/admin/submissions/{submission_id}/dispute")
def admin_dispute(
    submission_id: str,
    reason: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Stub: mark a submission as disputed. Full dispute workflow TBD."""
    try:
        sub = crud.dispute_submission(db, submission_id, reason)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _sub_dict(sub)


@router.get("/api/admin/audit")
def admin_audit_log(
    entity_type: str | None = Query(None),
    entity_id: str | None = Query(None),
    limit: int = Query(50, le=500),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Return recent audit log entries for governance review."""
    return crud.get_audit_log(db, entity_type, entity_id, limit)


@router.post("/api/admin/consensus/recompute/{service_id}")
def admin_recompute(
    service_id: str,
    methodology_version_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Manually trigger consensus recomputation for a service."""
    cr = crud.recompute_consensus(db, service_id, methodology_version_id)
    if not cr:
        return {"detail": "No published submissions; consensus cleared."}
    return {
        "service_id": cr.service_id,
        "consensus_score_1000": cr.consensus_score_1000,
        "consensus_grade": cr.consensus_grade,
        "confidence_index": cr.confidence_index,
        "computed_at": cr.computed_at,
    }
