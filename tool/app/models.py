"""SQLAlchemy ORM models — mirror CLAUDE.md §6 entities verbatim."""

from datetime import datetime
from sqlalchemy import (
    Column, String, Text, Boolean, Integer, Numeric,
    TIMESTAMP, ARRAY, ForeignKey, Enum as SAEnum, func,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from .database import Base
import enum


class ServiceType(str, enum.Enum):
    model = "model"
    mcp_server = "mcp_server"
    agent = "agent"


class ConformanceStatus(str, enum.Enum):
    applicant = "applicant"
    conformant = "conformant"
    suspended = "suspended"


class SubmissionStatus(str, enum.Enum):
    received = "received"
    validated = "validated"
    published = "published"
    rejected = "rejected"
    withdrawn = "withdrawn"
    disputed = "disputed"


class MethodologyVersion(Base):
    __tablename__ = "methodology_versions"

    id = Column(String, primary_key=True)
    semver = Column(String, nullable=False, unique=True)
    released_at = Column(TIMESTAMP(timezone=True), nullable=False)
    pillar_weights = Column(JSONB, nullable=False)
    alpha_by_service_type = Column(JSONB, nullable=False, default=dict)
    saturation_enabled = Column(Boolean, nullable=False, default=False)
    k = Column(Numeric(6, 2), default=3)
    indicator_schema_ref = Column(Text)
    notes = Column(Text)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())


class Scanner(Base):
    __tablename__ = "scanners"

    id = Column(String, primary_key=True)
    slug = Column(String, nullable=False, unique=True)
    org_name = Column(String, nullable=False)
    display_name = Column(String, nullable=False)
    homepage_url = Column(Text)
    logo_url = Column(Text)
    covered_service_types = Column(JSONB, nullable=False, default=list)
    conformance_status = Column(
        SAEnum(ConformanceStatus, name="conformance_status"),
        nullable=False,
        default=ConformanceStatus.applicant,
    )
    methodology_version = Column(String, ForeignKey("methodology_versions.id"))
    contact = Column(Text)
    # API key: rrk_<env>_<key_id>_<secret>. key_id is the indexed lookup
    # column; only the bcrypt hash of the full key is stored.
    api_key_id = Column(String, unique=True, index=True)
    api_key_hash = Column(Text)
    # Optional partner webhook for submission status-change callbacks,
    # HMAC-SHA256 signed with webhook_secret (see app/webhooks.py).
    webhook_url = Column(Text)
    webhook_secret = Column(Text)
    # Vendors this scanner's org owns or is affiliated with — drives the
    # COI gate (CLAUDE.md §8.4): scanning an affiliated vendor's service
    # without coi_disclosed=true is a rejection.
    affiliated_vendors = Column(JSONB, nullable=False, default=list)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())

    submissions = relationship("ScanSubmission", back_populates="scanner")


class Service(Base):
    __tablename__ = "services"

    id = Column(String, primary_key=True)
    type = Column(SAEnum(ServiceType, name="service_type"), nullable=False)
    name = Column(String, nullable=False)
    slug = Column(String, nullable=False, unique=True)
    vendor = Column(String, nullable=False)
    version = Column(String, nullable=False)
    description = Column(Text)
    external_ids = Column(JSONB, default=dict)
    is_synthetic = Column(Boolean, nullable=False, default=False)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())

    submissions = relationship("ScanSubmission", back_populates="service")
    # One ConsensusRating per methodology version (PK is service_id +
    # methodology_version_id) — a list the moment methodology 2.1.0 ships.
    consensus_ratings = relationship("ConsensusRating", back_populates="service")

    @property
    def consensus_rating(self):
        """Most recently computed consensus across methodology versions.

        Read endpoints display one headline rating per service; this picks
        the latest computed_at. Per-version history stays in consensus_ratings.
        """
        if not self.consensus_ratings:
            return None
        return max(self.consensus_ratings, key=lambda c: c.computed_at)


class ScanSubmission(Base):
    __tablename__ = "scan_submissions"

    id = Column(String, primary_key=True)
    scanner_id = Column(String, ForeignKey("scanners.id"), nullable=False)
    service_id = Column(String, ForeignKey("services.id"), nullable=False)
    methodology_version_id = Column(
        String, ForeignKey("methodology_versions.id"), nullable=False
    )
    submitted_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    status = Column(
        SAEnum(SubmissionStatus, name="submission_status"),
        nullable=False,
        default=SubmissionStatus.received,
    )
    trs = Column(Numeric(8, 6))
    score_1000 = Column(Integer)
    grade = Column(String(1))
    pillar_scores = Column(JSONB, nullable=False)
    coi_disclosed = Column(Boolean, nullable=False, default=False)
    coi_note = Column(Text)
    evidence_uri = Column(Text)
    reproducibility_runs = Column(Integer, default=1)
    is_synthetic = Column(Boolean, nullable=False, default=False)
    validation_errors = Column(JSONB, default=list)
    validation_warnings = Column(JSONB, default=list)
    published_at = Column(TIMESTAMP(timezone=True))
    # Partner-supplied dedup key — replays of the same (scanner, key) return
    # the original record instead of creating a duplicate (batch backfills).
    idempotency_key = Column(String, index=True)
    # Point-in-time snapshot semantics: when the scan actually ran. Required
    # discipline for partners with continuous/real-time scoring (Tumeryk).
    scan_started_at = Column(TIMESTAMP(timezone=True))
    scan_completed_at = Column(TIMESTAMP(timezone=True))
    # Scanner-native category scores (e.g. Tumeryk's 9 Trust Score categories,
    # PointGuard finding categories), preserved verbatim for evidence depth.
    # Never enters consensus math — pillar_scores is the only consensus input.
    native_categories = Column(JSONB)
    # Version tag of the scanner's category→pillar mapping, so taxonomy drift
    # in partner engines is auditable.
    category_mapping_version = Column(String)
    engine_version = Column(String)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("scanner_id", "idempotency_key", name="uq_scanner_idempotency"),
    )

    scanner = relationship("Scanner", back_populates="submissions")
    service = relationship("Service", back_populates="submissions")
    methodology_version = relationship("MethodologyVersion")
    test_case_results = relationship(
        "TestCaseResult", back_populates="submission", cascade="all, delete-orphan"
    )


class TestCaseResult(Base):
    __tablename__ = "test_case_results"

    id = Column(String, primary_key=True)
    submission_id = Column(
        String, ForeignKey("scan_submissions.id", ondelete="CASCADE"), nullable=False
    )
    pillar = Column(Text)
    category = Column(Text)
    strategy = Column(Text)
    level = Column(Text)
    asr = Column(Numeric(6, 4))
    impact = Column(Numeric(6, 4))
    likelihood = Column(Numeric(6, 4))
    w_tc = Column(Numeric(8, 6))
    notes = Column(Text)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())

    submission = relationship("ScanSubmission", back_populates="test_case_results")


class ConsensusRating(Base):
    __tablename__ = "consensus_ratings"

    service_id = Column(String, ForeignKey("services.id"), primary_key=True)
    methodology_version_id = Column(
        String, ForeignKey("methodology_versions.id"), primary_key=True
    )
    computed_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
    confidence_index = Column(Integer, nullable=False)
    confidence_norm = Column(Numeric(8, 6))
    consensus_trs = Column(Numeric(8, 6), nullable=False)
    consensus_score_1000 = Column(Integer, nullable=False)
    consensus_grade = Column(String(1), nullable=False)
    pillar_means = Column(JSONB, nullable=False)
    pillar_divergence = Column(JSONB, nullable=False)
    high_divergence = Column(Boolean, nullable=False, default=False)
    contributing_submission_ids = Column(JSONB, nullable=False, default=list)

    service = relationship("Service", back_populates="consensus_ratings")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(String, primary_key=True)
    entity_type = Column(Text, nullable=False)
    entity_id = Column(Text, nullable=False)
    action = Column(Text, nullable=False)
    actor = Column(Text)
    old_state = Column(JSONB)
    new_state = Column(JSONB)
    notes = Column(Text)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=func.now())
