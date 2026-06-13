"""Pydantic request/response schemas — mirror CLAUDE.md §6 + §7 API contract."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, field_validator


PILLARS = ["transparency", "reliability", "security", "privacy", "safety", "excessive_agency"]


# ---------------------------------------------------------------------------
# MethodologyVersion
# ---------------------------------------------------------------------------

class MethodologyVersionOut(BaseModel):
    id: str
    semver: str
    released_at: datetime
    pillar_weights: dict
    alpha_by_service_type: dict
    saturation_enabled: bool
    k: Optional[float]
    indicator_schema_ref: Optional[str]
    notes: Optional[str]

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Scanner
# ---------------------------------------------------------------------------

class ScannerOut(BaseModel):
    id: str
    slug: str
    org_name: str
    display_name: str
    homepage_url: Optional[str]
    logo_url: Optional[str]
    covered_service_types: list
    conformance_status: str
    methodology_version: Optional[str]
    contact: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class ScannerWithSubmissionsOut(ScannerOut):
    submissions: list = []


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class ServiceOut(BaseModel):
    id: str
    type: str
    name: str
    slug: str
    vendor: str
    version: str
    description: Optional[str]
    external_ids: Optional[dict]
    is_synthetic: bool
    created_at: datetime

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Divergence / Consensus
# ---------------------------------------------------------------------------

class PillarDivergence(BaseModel):
    spread: int
    stdev: float


class ConsensusRatingOut(BaseModel):
    service_id: str
    methodology_version_id: str
    computed_at: datetime
    confidence_index: int
    confidence_norm: Optional[float]
    consensus_trs: float
    consensus_score_1000: int
    consensus_grade: str
    pillar_means: dict
    pillar_divergence: dict
    high_divergence: bool
    contributing_submission_ids: list

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# ScanSubmission
# ---------------------------------------------------------------------------

class PillarScores(BaseModel):
    """Six per-pillar scores, 0–1000, HIGHER = SAFER.

    Polarity note for partners: this is the published RiskRubric display
    convention (concept paper §8). If your engine produces risk-polarity
    numbers (higher = worse, e.g. a 0–10 risk score or raw failure rates),
    convert before submitting. The API cross-checks trs against these
    scores and rejects gross polarity mismatches.
    """
    transparency: float
    reliability: float
    security: float
    privacy: float
    safety: float
    excessive_agency: float

    @field_validator("*", mode="before")
    @classmethod
    def check_range(cls, v):
        if not (0 <= float(v) <= 1000):
            raise ValueError(f"Pillar score {v} out of range [0, 1000]")
        return v


class TestCaseResultIn(BaseModel):
    """One test-case result — optional evidence depth.

    Per the D3 decision: pillar_scores summaries are the canonical input that
    drives consensus and the leaderboard. Test-case detail is NOT required and
    NEVER enters consensus math, but CSA requests it where partners can share
    it — it underpins quality control, divergence investigation, and bug
    detection across the scanner ecosystem.
    """
    pillar: Optional[str] = None
    category: Optional[str] = None
    strategy: Optional[str] = None     # may be a partner-proprietary strategy
    level: Optional[str] = None
    asr: Optional[float] = None
    impact: Optional[float] = None
    likelihood: Optional[float] = None
    w_tc: Optional[float] = None
    notes: Optional[str] = None

    @field_validator("asr", "impact", "likelihood")
    @classmethod
    def unit_range(cls, v):
        if v is not None and not (0.0 <= v <= 1.0):
            raise ValueError(f"value {v} out of range [0, 1]")
        return v


class ScanSubmissionCreate(BaseModel):
    """One scanner's point-in-time evaluation of one service.

    Required: service_id, methodology_version_id, trs, pillar_scores.
    Strongly recommended: idempotency_key (dedup on retries/backfills),
    scan_started_at/scan_completed_at (snapshot window), evidence_uri.
    Optional passthrough (never enters consensus math): native_categories +
    category_mapping_version preserve the scanner's own taxonomy;
    test_case_results carry per-test evidence for QC and bug detection.
    """
    service_id: str
    methodology_version_id: str
    trs: float
    pillar_scores: PillarScores
    coi_disclosed: bool = False
    coi_note: Optional[str] = None
    evidence_uri: Optional[str] = None
    reproducibility_runs: int = 1
    is_synthetic: bool = False
    idempotency_key: Optional[str] = None
    scan_started_at: Optional[datetime] = None
    scan_completed_at: Optional[datetime] = None
    native_categories: Optional[dict] = None
    category_mapping_version: Optional[str] = None
    engine_version: Optional[str] = None
    test_case_results: Optional[list[TestCaseResultIn]] = None

    @field_validator("trs")
    @classmethod
    def trs_range(cls, v):
        if not (0.0 <= v <= 1.0):
            raise ValueError(f"TRS {v} out of range [0, 1]")
        return v

    @field_validator("idempotency_key")
    @classmethod
    def idempotency_key_len(cls, v):
        if v is not None and not (1 <= len(v) <= 200):
            raise ValueError("idempotency_key must be 1–200 characters")
        return v

    @field_validator("test_case_results")
    @classmethod
    def test_case_cap(cls, v):
        if v is not None and len(v) > 5000:
            raise ValueError("test_case_results capped at 5000 per submission")
        return v


class BatchSubmissionRequest(BaseModel):
    """Bulk ingestion envelope — up to 500 submissions per call.

    Designed for large partner backfills (e.g. an MCP-server corpus).
    Items are processed independently: one invalid item never fails the
    batch. Pair with per-item idempotency_key values so the whole batch
    is safely retryable.
    """
    submissions: list[ScanSubmissionCreate]

    @field_validator("submissions")
    @classmethod
    def batch_size(cls, v):
        if not (1 <= len(v) <= 500):
            raise ValueError("Batch must contain 1–500 submissions")
        return v


class ScanSubmissionOut(BaseModel):
    id: str
    scanner_id: str
    service_id: str
    methodology_version_id: str
    submitted_at: datetime
    status: str
    trs: Optional[float]
    score_1000: Optional[int]
    grade: Optional[str]
    pillar_scores: dict
    coi_disclosed: bool
    coi_note: Optional[str]
    evidence_uri: Optional[str]
    reproducibility_runs: Optional[int]
    is_synthetic: bool
    validation_errors: Optional[list]
    validation_warnings: Optional[list] = None
    published_at: Optional[datetime]
    idempotency_key: Optional[str] = None
    scan_started_at: Optional[datetime] = None
    scan_completed_at: Optional[datetime] = None
    native_categories: Optional[dict] = None
    category_mapping_version: Optional[str] = None
    engine_version: Optional[str] = None
    scanner: Optional[ScannerOut] = None

    class Config:
        from_attributes = True


class BatchItemResult(BaseModel):
    index: int
    submission_id: Optional[str] = None
    status: str                      # received | rejected | replayed | error
    errors: list = []
    warnings: list = []


class BatchSubmissionResponse(BaseModel):
    total: int
    received: int
    rejected: int
    replayed: int
    results: list[BatchItemResult]


# ---------------------------------------------------------------------------
# Composite responses
# ---------------------------------------------------------------------------

class ServiceSummaryOut(ServiceOut):
    consensus: Optional[ConsensusRatingOut] = None


class ServiceDetailOut(ServiceOut):
    consensus: Optional[ConsensusRatingOut] = None
    submissions: list[ScanSubmissionOut] = []


class LeaderboardRowOut(BaseModel):
    service: ServiceOut
    consensus_score_1000: int
    consensus_grade: str
    consensus_trs: float
    confidence_index: int
    high_divergence: bool
    pillar_means: dict
    pillar_divergence: dict


class CompareItemOut(BaseModel):
    service: ServiceOut
    consensus: Optional[ConsensusRatingOut]
    submissions: list[ScanSubmissionOut]


class ScannerDetailOut(ScannerOut):
    submissions: list[ScanSubmissionOut] = []
