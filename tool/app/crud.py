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
    ConsensusRating, AuditLog, SubmissionStatus, TestCaseResult,
)
from .webhooks import notify_status_change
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
    query = db.query(Service).options(joinedload(Service.consensus_ratings))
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
            joinedload(Service.consensus_ratings),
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
        svc_type = svc.type.value if hasattr(svc.type, "value") else svc.type
        if type_filter and svc_type != type_filter:
            continue
        rows.append(c)

    reverse = sort != "consensus_trs"
    def sort_key(c):
        # ?pillar= ranks by that pillar's consensus mean (§7 contract)
        if pillar and pillar in (c.pillar_means or {}):
            return c.pillar_means[pillar]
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

# Tolerance for the TRS ↔ pillar-composite consistency gate. TRS comes from
# test-case-level math (dynamic penalty included) while pillar scores are
# aggregates, so they legitimately differ — but a POLARITY mistake (sending
# risk-is-high-good or safe-is-low data) produces a gross mismatch this catches.
TRS_PILLAR_TOLERANCE = 0.25

POLARITY_HINT = (
    "Check score polarity: pillar_scores are 0-1000 HIGHER=SAFER and "
    "trs is 0-1 HIGHER=RISK. A near-inverted relationship between the two "
    "usually means one of them was submitted in the wrong polarity."
)


def _validate_submission(
    db: Session,
    scanner: Scanner,
    data: dict,
) -> tuple[list[str], list[str]]:
    """Run all conformance gates from CLAUDE.md §8.4.

    Returns (errors, warnings). Any error → the submission is stored with
    status=rejected. Warnings are advisory and stored alongside.
    """
    errors: list[str] = []
    warnings: list[str] = []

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

    # COI gate (CLAUDE.md §8.4): scanning a service from the scanner's own
    # org or a declared affiliate requires coi_disclosed=true.
    if svc and not data.get("coi_disclosed", False):
        vendor_lower = (svc.vendor or "").strip().lower()
        affiliates = {
            (a or "").strip().lower() for a in (scanner.affiliated_vendors or [])
        }
        affiliates.add((scanner.org_name or "").strip().lower())
        if vendor_lower and vendor_lower in affiliates:
            errors.append(
                f"Conflict of interest: service vendor {svc.vendor!r} is affiliated "
                f"with scanner org {scanner.org_name!r} but coi_disclosed is not true. "
                "Set coi_disclosed=true and provide coi_note to submit."
            )

    # TRS ↔ pillar consistency (polarity tripwire, not an equality check)
    if not errors and mv:
        pillar_scores = data["pillar_scores"]
        weights = mv.pillar_weights or {}
        if weights:
            composite = sum(
                pillar_scores[p] * weights.get(p, 0.0) for p in pillar_scores
            )
            implied_trs = 1.0 - composite / 1000.0
            if abs(implied_trs - float(data["trs"])) > TRS_PILLAR_TOLERANCE:
                errors.append(
                    f"TRS {data['trs']:.3f} is inconsistent with the weighted pillar "
                    f"composite (implies TRS ≈ {implied_trs:.3f}; tolerance "
                    f"±{TRS_PILLAR_TOLERANCE}). {POLARITY_HINT}"
                )

    # Reproducibility (conformance §7.2): advisory below 2 runs until the
    # V2 spec fixes per-service-type minimums.
    if data.get("reproducibility_runs", 1) < 2:
        warnings.append(
            "reproducibility_runs < 2: conformance requires stable scores across "
            "re-runs; submissions with a single run may receive extra review."
        )

    # Snapshot window recommended for continuous-scoring engines
    if not data.get("scan_completed_at"):
        warnings.append(
            "scan_completed_at not provided: published scores are point-in-time "
            "snapshots; supplying the scan window is strongly recommended."
        )

    return errors, warnings


def get_submission_by_idempotency_key(
    db: Session, scanner_id: str, idempotency_key: str
) -> ScanSubmission | None:
    return (
        db.query(ScanSubmission)
        .filter(
            ScanSubmission.scanner_id == scanner_id,
            ScanSubmission.idempotency_key == idempotency_key,
        )
        .first()
    )


def get_submission_for_scanner(
    db: Session, scanner_id: str, submission_id: str
) -> ScanSubmission | None:
    return (
        db.query(ScanSubmission)
        .filter(
            ScanSubmission.id == submission_id,
            ScanSubmission.scanner_id == scanner_id,
        )
        .first()
    )


def get_test_case_results(db: Session, submission_id: str) -> list:
    """Test-case evidence for one submission (QC / bug detection, D3)."""
    rows = (
        db.query(TestCaseResult)
        .filter(TestCaseResult.submission_id == submission_id)
        .all()
    )
    return [
        {
            "id": r.id, "pillar": r.pillar, "category": r.category,
            "strategy": r.strategy, "level": r.level,
            "asr": float(r.asr) if r.asr is not None else None,
            "impact": float(r.impact) if r.impact is not None else None,
            "likelihood": float(r.likelihood) if r.likelihood is not None else None,
            "w_tc": float(r.w_tc) if r.w_tc is not None else None,
            "notes": r.notes,
        }
        for r in rows
    ]


def list_submissions_for_scanner(
    db: Session,
    scanner_id: str,
    status: str | None = None,
    limit: int = 50,
) -> list:
    q = (
        db.query(ScanSubmission)
        .filter(ScanSubmission.scanner_id == scanner_id)
        .order_by(ScanSubmission.submitted_at.desc())
    )
    if status:
        q = q.filter(ScanSubmission.status == status)
    return q.limit(limit).all()


def create_submission(
    db: Session,
    scanner: Scanner,
    data: dict,
    actor: str = "scanner",
) -> tuple[ScanSubmission, bool]:
    """Ingest a new submission.

    Returns (submission, replayed). If the scanner supplied an
    idempotency_key already seen, the original record is returned with
    replayed=True and nothing new is written (safe retries / backfills).
    """
    idem = data.get("idempotency_key")
    if idem:
        existing = get_submission_by_idempotency_key(db, scanner.id, idem)
        if existing:
            return existing, True

    errors, warnings = _validate_submission(db, scanner, data)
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
        validation_warnings=warnings,
        idempotency_key=idem,
        scan_started_at=data.get("scan_started_at"),
        scan_completed_at=data.get("scan_completed_at"),
        native_categories=data.get("native_categories"),
        category_mapping_version=data.get("category_mapping_version"),
        engine_version=data.get("engine_version"),
    )
    db.add(sub)
    db.flush()

    # Optional test-case evidence (D3): stored for QC / bug detection, never
    # enters consensus math. Persisted even on rejected submissions so the
    # evidence behind a failed gate is auditable.
    for tc in (data.get("test_case_results") or []):
        db.add(TestCaseResult(
            id=str(uuid.uuid4()),
            submission_id=sub.id,
            pillar=tc.get("pillar"),
            category=tc.get("category"),
            strategy=tc.get("strategy"),
            level=tc.get("level"),
            asr=tc.get("asr"),
            impact=tc.get("impact"),
            likelihood=tc.get("likelihood"),
            w_tc=tc.get("w_tc"),
            notes=tc.get("notes"),
        ))
    db.flush()

    _audit(db, "submission", sub.id, "create", actor, None, {"status": status.value})
    db.commit()
    db.refresh(sub)

    notify_status_change(
        scanner.webhook_url, scanner.webhook_secret,
        sub.id, sub.service_id, None, status.value,
        validation_errors=errors or None,
    )
    return sub, False


# The submission lifecycle (CLAUDE.md §8.1.6) as enforced transitions.
# received → validated → published; rejection allowed pre-publication;
# published scores can only move to disputed/withdrawn (append-only:
# corrections are NEW submissions, never edits).
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "received":  {"validated", "rejected", "withdrawn"},
    "validated": {"published", "rejected", "withdrawn"},
    "published": {"disputed", "withdrawn"},
    "disputed":  {"published", "withdrawn"},
    "rejected":  set(),       # terminal — resubmit instead
    "withdrawn": set(),       # terminal
}


class InvalidTransition(ValueError):
    """Raised when a status change violates the submission lifecycle."""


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

    if new_status.value not in ALLOWED_TRANSITIONS.get(old_status, set()):
        raise InvalidTransition(
            f"Cannot transition submission {submission_id} from "
            f"{old_status!r} to {new_status.value!r}. Allowed from {old_status!r}: "
            f"{sorted(ALLOWED_TRANSITIONS.get(old_status, set())) or 'none (terminal)'}"
        )

    sub.status = new_status
    if new_status == SubmissionStatus.published:
        sub.published_at = datetime.now(timezone.utc)
    db.flush()
    _audit(db, "submission", sub.id, new_status.value, actor,
           {"status": old_status}, {"status": new_status.value}, notes)
    db.commit()
    db.refresh(sub)

    if sub.scanner:
        notify_status_change(
            sub.scanner.webhook_url, sub.scanner.webhook_secret,
            sub.id, sub.service_id, old_status, new_status.value,
        )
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


def withdraw_submission(
    db: Session, submission_id: str, reason: str, actor: str = "admin"
) -> ScanSubmission:
    """Withdraw a submission. If it was published, consensus is recomputed."""
    sub = db.query(ScanSubmission).get(submission_id)
    was_published = sub is not None and (
        (sub.status.value if hasattr(sub.status, "value") else sub.status) == "published"
    )
    sub = _transition_submission(db, submission_id, SubmissionStatus.withdrawn, actor, reason)
    if was_published:
        recompute_consensus(db, sub.service_id, sub.methodology_version_id)
    return sub


def set_scanner_conformance(
    db: Session, scanner_slug: str, new_status: str, reason: str, actor: str = "admin"
) -> tuple[Scanner, list[str]]:
    """Change a scanner's conformance status (suspend/reinstate).

    Suspension immediately removes the scanner's published submissions from
    consensus: every affected (service, methodology_version) pair is
    recomputed, with the exclusion reason in the audit log (§8.1.6).
    Reinstatement recomputes the same set to bring them back.
    """
    scanner = db.query(Scanner).filter(Scanner.slug == scanner_slug).first()
    if not scanner:
        raise ValueError(f"Scanner {scanner_slug!r} not found")

    old = (
        scanner.conformance_status.value
        if hasattr(scanner.conformance_status, "value")
        else scanner.conformance_status
    )
    scanner.conformance_status = new_status
    db.flush()
    _audit(db, "scanner", scanner.id, f"conformance:{new_status}", actor,
           {"conformance_status": old}, {"conformance_status": new_status}, reason)
    db.commit()

    # Recompute consensus for every service this scanner has published against
    affected = (
        db.query(
            ScanSubmission.service_id, ScanSubmission.methodology_version_id
        )
        .filter(
            ScanSubmission.scanner_id == scanner.id,
            ScanSubmission.status == SubmissionStatus.published,
        )
        .distinct()
        .all()
    )
    recomputed = []
    for service_id, mv_id in affected:
        recompute_consensus(db, service_id, mv_id)
        recomputed.append(service_id)
    return scanner, recomputed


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
