"""
Submission ingestion + governance endpoints.

Partner-facing (scanner API key — `Authorization: Bearer rrk_...`):
    POST /api/submissions             single submission
    POST /api/submissions/batch       up to 500 per call (bulk backfills)
    GET  /api/submissions             list own submissions
    GET  /api/submissions/{id}        poll one submission's status

Status codes partners should handle:
    201  stored, status=received (enters human review → publish)
    200  idempotent replay — the original record is returned unchanged
    422  failed validation gates — stored with status=rejected for audit;
         the response body carries machine-readable `validation_errors`
    401/403  missing/invalid/non-conformant API key

Admin (X-Admin-Key): lifecycle transitions, scanner governance, key issuance.
"""

from fastapi import APIRouter, Depends, HTTPException, Body, Query, Response
from sqlalchemy.orm import Session
from ..database import get_db
from ..schemas import (
    ScanSubmissionCreate, BatchSubmissionRequest,
    BatchSubmissionResponse, BatchItemResult,
)
from ..auth import get_scanner_from_key, verify_admin, generate_api_key
from ..models import Scanner
from .. import crud
from ..crud import InvalidTransition
from .services import _sub_dict

router = APIRouter(tags=["submissions"])


@router.post("/api/submissions", status_code=201)
def create_submission(
    payload: ScanSubmissionCreate,
    response: Response,
    db: Session = Depends(get_db),
    scanner: Scanner = Depends(get_scanner_from_key),
):
    """Ingest a scan submission from a conformant scanner partner.

    Returns 201 (received), 200 (idempotent replay), or 422 (rejected,
    with validation_errors). Rejected submissions are retained append-only
    for audit; fix the payload and resubmit with a new idempotency_key.
    """
    sub, replayed = crud.create_submission(
        db, scanner, payload.model_dump(), actor=scanner.slug
    )
    body = _sub_dict(sub)
    if replayed:
        response.status_code = 200
        response.headers["X-Idempotent-Replay"] = "true"
        return body
    if sub.status.value == "rejected":
        raise HTTPException(status_code=422, detail={
            "message": "Submission failed validation gates and was stored as rejected.",
            "submission": {
                "id": sub.id,
                "status": "rejected",
                "validation_errors": sub.validation_errors,
                "validation_warnings": sub.validation_warnings,
            },
        })
    return body


@router.post("/api/submissions/batch", response_model=BatchSubmissionResponse)
def create_submissions_batch(
    payload: BatchSubmissionRequest,
    db: Session = Depends(get_db),
    scanner: Scanner = Depends(get_scanner_from_key),
):
    """Bulk ingestion — up to 500 submissions per call.

    Items are processed independently; one invalid item never fails the
    batch. Always returns 200 with a per-item result list (index-aligned
    with the request). Use per-item idempotency_key values to make the
    whole batch safely retryable.
    """
    results: list[BatchItemResult] = []
    counts = {"received": 0, "rejected": 0, "replayed": 0}
    for i, item in enumerate(payload.submissions):
        try:
            sub, replayed = crud.create_submission(
                db, scanner, item.model_dump(), actor=scanner.slug
            )
            if replayed:
                status = "replayed"
            else:
                status = sub.status.value  # received | rejected
            counts[status] = counts.get(status, 0) + 1
            results.append(BatchItemResult(
                index=i,
                submission_id=sub.id,
                status=status,
                errors=sub.validation_errors or [],
                warnings=sub.validation_warnings or [],
            ))
        except Exception as exc:  # defensive: never fail the whole batch
            db.rollback()
            results.append(BatchItemResult(
                index=i, submission_id=None, status="error", errors=[str(exc)],
            ))
    return BatchSubmissionResponse(
        total=len(payload.submissions),
        received=counts.get("received", 0),
        rejected=counts.get("rejected", 0),
        replayed=counts.get("replayed", 0),
        results=results,
    )


@router.get("/api/submissions")
def list_own_submissions(
    status: str | None = Query(None, description="Filter by status"),
    limit: int = Query(50, le=500),
    db: Session = Depends(get_db),
    scanner: Scanner = Depends(get_scanner_from_key),
):
    """List the authenticated scanner's own submissions, newest first."""
    subs = crud.list_submissions_for_scanner(db, scanner.id, status, limit)
    return [_sub_dict(s) for s in subs]


@router.get("/api/submissions/{submission_id}")
def get_own_submission(
    submission_id: str,
    db: Session = Depends(get_db),
    scanner: Scanner = Depends(get_scanner_from_key),
):
    """Poll one submission's status (scoped to the authenticated scanner)."""
    sub = crud.get_submission_for_scanner(db, scanner.id, submission_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")
    return _sub_dict(sub)


# ---------------------------------------------------------------------------
# Admin: status transitions
# ---------------------------------------------------------------------------

def _transition(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except InvalidTransition as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/api/admin/submissions/{submission_id}/validate")
def admin_validate(
    submission_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    return _sub_dict(_transition(crud.validate_submission, db, submission_id))


@router.post("/api/admin/submissions/{submission_id}/publish")
def admin_publish(
    submission_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Publish a validated submission. Triggers consensus recomputation."""
    return _sub_dict(_transition(crud.publish_submission, db, submission_id))


@router.post("/api/admin/submissions/{submission_id}/reject")
def admin_reject(
    submission_id: str,
    reason: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    return _sub_dict(_transition(crud.reject_submission, db, submission_id, reason))


@router.post("/api/admin/submissions/{submission_id}/withdraw")
def admin_withdraw(
    submission_id: str,
    reason: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Withdraw a submission. Published submissions leave consensus immediately."""
    return _sub_dict(_transition(crud.withdraw_submission, db, submission_id, reason))


@router.post("/api/admin/submissions/{submission_id}/dispute")
def admin_dispute(
    submission_id: str,
    reason: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Stub: mark a submission as disputed. Full dispute workflow TBD."""
    return _sub_dict(_transition(crud.dispute_submission, db, submission_id, reason))


# ---------------------------------------------------------------------------
# Admin: scanner governance (suspension, key issuance)
# ---------------------------------------------------------------------------

@router.post("/api/admin/scanners/{slug}/suspend")
def admin_suspend_scanner(
    slug: str,
    reason: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Suspend a scanner. Its published scores leave consensus immediately
    (every affected service is recomputed), with the reason audit-logged."""
    try:
        scanner, recomputed = crud.set_scanner_conformance(
            db, slug, "suspended", reason
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {
        "slug": scanner.slug,
        "conformance_status": "suspended",
        "consensus_recomputed_for": recomputed,
    }


@router.post("/api/admin/scanners/{slug}/reinstate")
def admin_reinstate_scanner(
    slug: str,
    reason: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Reinstate a suspended scanner; its published scores re-enter consensus."""
    try:
        scanner, recomputed = crud.set_scanner_conformance(
            db, slug, "conformant", reason
        )
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {
        "slug": scanner.slug,
        "conformance_status": "conformant",
        "consensus_recomputed_for": recomputed,
    }


@router.post("/api/admin/scanners/{slug}/keys", status_code=201)
def admin_issue_key(
    slug: str,
    env: str = Body("live", embed=True),
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Issue (or rotate) the API key for a scanner.

    The raw key appears ONCE in this response and is never retrievable
    again — deliver it to the partner over a secure channel. Rotating
    invalidates the previous key immediately.
    """
    scanner = db.query(Scanner).filter(Scanner.slug == slug).first()
    if not scanner:
        raise HTTPException(status_code=404, detail=f"Scanner {slug!r} not found")
    raw_key, key_id, key_hash = generate_api_key(env)
    scanner.api_key_id = key_id
    scanner.api_key_hash = key_hash
    db.commit()
    crud._audit(db, "scanner", scanner.id, "key_issued", "admin",
                None, {"api_key_id": key_id})
    db.commit()
    return {
        "scanner": scanner.slug,
        "api_key": raw_key,
        "key_id": key_id,
        "note": "Store this key now — it is shown once and only the hash is retained.",
    }


@router.get("/api/admin/submissions/{submission_id}/test-cases")
def admin_test_cases(
    submission_id: str,
    db: Session = Depends(get_db),
    _: None = Depends(verify_admin),
):
    """Test-case evidence behind a submission, for QC and bug detection (D3).

    Optional partner-supplied detail; never enters consensus math.
    """
    return crud.get_test_case_results(db, submission_id)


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
