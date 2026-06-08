"""
Database operations: queries, submission ingestion, consensus recomputation.
All consensus math is delegated to consensus.py (no math here).
"""

import uuid
from datetime import datetime, timezone
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import and_

from .models import (
    Service, Scanner, MethodologyVersion, ScanSubmission,
    ConsensusRating, AuditLog, SubmissionStatus,
)
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from consensus import (
    compute_consensus, trs_to_score, compute_grade,
    validate_submission_scores, validate_trs,
)


# ---------------------------------------------------------------------------
# Read helpers
# ---------------------------------------------------------------------------

def get_current_methodology(db: Session) -> MethodologyVersion | None:
    return (
        db.query(MethodologyVersion)
        .order_by(MethodologyVersion.released_at.desc())
        .first()
    )


def get_services(
    db: Session,
    type_filter: str | None = None,
    grade_filter: str | None = None,
    min_confidence: int | None = None,
    q: str | None = None,
) -> list:
    query = db.query(Service).options(joinedload(Service.consensus_rating))
    if type_filter:
        query = query.filter(Service.type == type_filter)
    if q:
        query = query.filter(
            Service.name.ilike(f"%{q}%") | Service.vendor.ilike(f"%{q}%")
        )
    services = query.all()

    results = []
    for svc in services:
        c = svc.consensus_rating
        if grade_filter and (not c or c.consensus_grade != grade_filter):
            continue
        if min_confidence and (not c or c.confidence_index < min_confidence):
            continue
        results.append(svc)
    return results


def get_service_by_slug(db: Session, slug: str) -> Service | None:
    return (
        db.query(Service)
        .options(
            joinedload(Service.consensus_rating),
            joinedload(Service.submissions).joinedload(ScanSubmission.scanner),
        )
        .filter(Service.slug == slug)
        .first()
    )


def get_leaderboard(
    db: Session,
    type_filter: str | None = None,
    sort: str = "consensus_score_1000",
    pillar: str | None = None,
) -> list:
    query = db.query(ConsensusRating).options(
        joinedload(ConsensusRating.service)
    )
    results = query.all()

    rows = []
    for c in results:
        svc = c.service
        if not svc:
            continue
        if type_filter and svc.type != type_filter:
            continue
        rows.append(c)

    reverse = sort != "consensus_trs"
    def sort_key(c):
        if sort == "consensus_trs":
            return float(c.consensus_trs)
        if sort == "confidence_index":
            return c.confidence_index
        return c.consensus_score_1000

    rows.sort(key=sort_key, reverse=reverse)
    return rows


def get_scanner_by_slug(db: Session, slug: str) -> Scanner | None:
    return (
        db.query(Scanner)
        .options(
            joinedload(Scanner.submissions).joinedload(ScanSubmission.service)
        )
        .filter(Scanner.slug == slug)
        .first()
    )


def get_compare(db: Session, slugs: list[str]) -> list:
    results = []
    for slug in slugs:
        svc = get_service_by_slug(db, slug)
        if svc:
            results.append(svc)
    return results


# ---------------------------------------------------------------------------
# Submission ingestion pipeline
# ---------------------------------------------------------------------------

def _validate_submission(
    db: Session,
    scanner: Scanner,
    data: dict,
) -> list[str]:
    """Run all conformance gates from CLAUDE.md §8.4. Return error list."""
    errors = []

    # Pillar scores present and in range
    errors.extend(validate_submission_scores(data.get("pillar_scores", {})))

    # TRS in range
    errors.extend(validate_trs(data.get("trs", 0)))

    # Methodology version known
    mv = db.query(MethodologyVersion).get(data.get("methodology_version_id"))
    if not mv:
        errors.append(f"Unknown methodology_version_id: {data.get('methodology_version_id')!r}")

    # Scanner covers this service type
    svc = db.query(Service).get(data.get("service_id"))
    if svc:
        svc_type = svc.type.value if hasattr(svc.type, "value") else svc.type
        if svc_type not in (scanner.covered_service_types or []):
            errors.append(
                f"Scanner {scanner.slug!r} does not cover service type {svc_type!r}"
            )
    else:
        errors.append(f"Unknown service_id: {data.get('service_id')!r}")

    # COI: if scanner owns the vendor and coi_disclosed is not True → reject
    # (stub: full org-affiliation graph not yet built; log as advisory)

    return errors


def create_submission(
    db: Session,
    scanner: Scanner,
    data: dict,
    actor: str = "scanner",
) -> ScanSubmission:
    """Ingest a new submission. Returns the created (received) submission."""
    errors = _validate_submission(db, scanner, data)
    status = SubmissionStatus.received if not errors else SubmissionStatus.rejected

    score_1000 = trs_to_score(data["trs"])
    grade = compute_grade(score_1000)

    sub = ScanSubmission(
        id=str(uuid.uuid4()),
        scanner_id=scanner.id,
        service_id=data["service_id"],
        methodology_version_id=data["methodology_version_id"],
        trs=data["trs"],
        score_1000=score_1000,
        grade=grade,
        pillar_scores=data["pillar_scores"],
        coi_disclosed=data.get("coi_disclosed", False),
        coi_note=data.get("coi_note"),
        evidence_uri=data.get("evidence_uri"),
        reproducibility_runs=data.get("reproducibility_runs", 1),
        is_synthetic=data.get("is_synthetic", False),
        status=status,
        validation_errors=errors,
    )
    db.add(sub)
    db.flush()

    _audit(db, "submission", sub.id, "create", actor, None, {"status": status.value})
    db.commit()
    db.refresh(sub)
    return sub


def _transition_submission(
    db: Session,
    submission_id: str,
    new_status: SubmissionStatus,
    actor: str,
    notes: str | None = None,
) -> ScanSubmission:
    sub = db.query(ScanSubmission).get(submission_id)
    if not sub:
        raise ValueError(f"Submission {submission_id!r} not found")
    old_status = sub.status.value if hasattr(sub.status, "value") else sub.status
    sub.status = new_status
    if new_status == SubmissionStatus.published:
        sub.published_at = datetime.now(timezone.utc)
    db.flush()
    _audit(db, "submission", sub.id, new_status.value, actor,
           {"status": old_status}, {"status": new_status.value}, notes)
    db.commit()
    db.refresh(sub)
    return sub


def validate_submission(db: Session, submission_id: str, actor: str = "admin") -> ScanSubmission:
    return _transition_submission(db, submission_id, SubmissionStatus.validated, actor)


def publish_submission(db: Session, submission_id: str, actor: str = "admin") -> ScanSubmission:
    sub = _transition_submission(db, submission_id, SubmissionStatus.published, actor)
    recompute_consensus(db, sub.service_id, sub.methodology_version_id)
    return sub


def reject_submission(
    db: Session, submission_id: str, reason: str, actor: str = "admin"
) -> ScanSubmission:
    return _transition_submission(db, submission_id, SubmissionStatus.rejected, actor, reason)


# ---------------------------------------------------------------------------
# Consensus recomputation
# ---------------------------------------------------------------------------

def recompute_consensus(
    db: Session,
    service_id: str,
    methodology_version_id: str,
) -> ConsensusRating | None:
    """Recompute and upsert ConsensusRating for a service+version pair."""
    mv = db.query(MethodologyVersion).get(methodology_version_id)
    if not mv:
        return None

    published_subs = (
        db.query(ScanSubmission)
        .join(Scanner, ScanSubmission.scanner_id == Scanner.id)
        .filter(
            and_(
                ScanSubmission.service_id == service_id,
                ScanSubmission.methodology_version_id == methodology_version_id,
                ScanSubmission.status == SubmissionStatus.published,
                Scanner.conformance_status == "conformant",
            )
        )
        .all()
    )

    sub_dicts = [
        {
            "id": s.id,
            "scanner_id": s.scanner_id,
            "pillar_scores": s.pillar_scores,
        }
        for s in published_subs
    ]

    result = compute_consensus(
        service_id=service_id,
        methodology_version_id=methodology_version_id,
        submissions=sub_dicts,
        pillar_weights=mv.pillar_weights,
    )

    existing = db.query(ConsensusRating).get((service_id, methodology_version_id))

    if result is None:
        if existing:
            db.delete(existing)
            db.commit()
        return None

    if existing:
        for k, v in result.items():
            if k not in ("service_id", "methodology_version_id"):
                setattr(existing, k, v)
        existing.computed_at = datetime.now(timezone.utc)
        cr = existing
    else:
        cr = ConsensusRating(
            service_id=service_id,
            methodology_version_id=methodology_version_id,
            computed_at=datetime.now(timezone.utc),
            **{k: v for k, v in result.items() if k not in ("service_id", "methodology_version_id")},
        )
        db.add(cr)

    _audit(db, "consensus", service_id, "recompute", "system",
           None, {"score": result["consensus_score_1000"], "confidence": result["confidence_index"]})
    db.commit()
    db.refresh(cr)
    return cr


def dispute_submission(db: Session, submission_id: str, reason: str, actor: str = "admin") -> ScanSubmission:
    """Stub: mark a submission as disputed. Full workflow (evidence review, appeals) deferred."""
    return _transition_submission(db, submission_id, SubmissionStatus.disputed, actor, reason)


def get_audit_log(
    db: Session,
    entity_type: str | None = None,
    entity_id: str | None = None,
    limit: int = 50,
) -> list:
    query = db.query(AuditLog).order_by(AuditLog.created_at.desc())
    if entity_type:
        query = query.filter(AuditLog.entity_type == entity_type)
    if entity_id:
        query = query.filter(AuditLog.entity_id == entity_id)
    entries = query.limit(limit).all()
    return [
        {
            "id": e.id,
            "entity_type": e.entity_type,
            "entity_id": e.entity_id,
            "action": e.action,
            "actor": e.actor,
            "old_state": e.old_state,
            "new_state": e.new_state,
            "notes": e.notes,
            "created_at": e.created_at,
        }
        for e in entries
    ]


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

def _audit(
    db: Session,
    entity_type: str,
    entity_id: str,
    action: str,
    actor: str,
    old_state: dict | None,
    new_state: dict | None,
    notes: str | None = None,
):
    entry = AuditLog(
        id=str(uuid.uuid4()),
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        old_state=old_state,
        new_state=new_state,
        notes=notes,
    )
    db.add(entry)
