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


class ScanSubmissionCreate(BaseModel):
    service_id: str
    methodology_version_id: str
    trs: float
    pillar_scores: dict
    coi_disclosed: bool = False
    coi_note: Optional[str] = None
    evidence_uri: Optional[str] = None
    reproducibility_runs: int = 1
    is_synthetic: bool = False

    @field_validator("trs")
    @classmethod
    def trs_range(cls, v):
        if not (0.0 <= v <= 1.0):
            raise ValueError(f"TRS {v} out of range [0, 1]")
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
    published_at: Optional[datetime]
    scanner: Optional[ScannerOut] = None

    class Config:
        from_attributes = True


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
