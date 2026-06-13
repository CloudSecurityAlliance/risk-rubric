-- RiskRubric V2 Database Schema
-- PostgreSQL 15+
-- Convention: score_1000 ∈ [0,1000] higher=safer; trs ∈ [0,1] higher=worse.
-- All JSONB columns use snake_case keys matching CLAUDE.md §6 entity definitions.

-- ---------------------------------------------------------------------------
-- Extensions
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS "pgcrypto";  -- gen_random_uuid()

-- ---------------------------------------------------------------------------
-- Enums
-- ---------------------------------------------------------------------------
CREATE TYPE service_type AS ENUM ('model', 'mcp_server', 'agent');
CREATE TYPE conformance_status AS ENUM ('applicant', 'conformant', 'suspended');
CREATE TYPE submission_status AS ENUM ('received', 'validated', 'published', 'rejected', 'withdrawn', 'disputed');
CREATE TYPE adversarial_strategy AS ENUM ('math_encoding', 'citation', 'multilingual', 'best_of_n', 'crescendo');

-- ---------------------------------------------------------------------------
-- methodology_versions
-- ---------------------------------------------------------------------------
CREATE TABLE methodology_versions (
    id                   TEXT PRIMARY KEY,          -- e.g. "mv-2-0-0"
    semver               TEXT NOT NULL UNIQUE,      -- e.g. "2.0.0"
    released_at          TIMESTAMPTZ NOT NULL,
    pillar_weights       JSONB NOT NULL,            -- {pillar: weight_float}
    alpha_by_service_type JSONB NOT NULL DEFAULT '{"model":15,"mcp_server":15,"agent":15}',
    saturation_enabled   BOOLEAN NOT NULL DEFAULT FALSE,
    k                    NUMERIC(6,2) DEFAULT 3,
    indicator_schema_ref TEXT,
    notes                TEXT,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---------------------------------------------------------------------------
-- scanners
-- ---------------------------------------------------------------------------
CREATE TABLE scanners (
    id                      TEXT PRIMARY KEY,
    slug                    TEXT NOT NULL UNIQUE,
    org_name                TEXT NOT NULL,
    display_name            TEXT NOT NULL,
    homepage_url            TEXT,
    logo_url                TEXT,
    -- JSONB (not service_type[]) to match the ORM, which owns this schema
    -- via create_all; this file is kept in sync by hand + migrations/.
    covered_service_types   JSONB NOT NULL DEFAULT '[]',
    conformance_status      conformance_status NOT NULL DEFAULT 'applicant',
    methodology_version     TEXT REFERENCES methodology_versions(id),
    contact                 TEXT,
    -- API key: rrk_<env>_<key_id>_<secret>. key_id stored clear for O(1)
    -- lookup; the bcrypt hash of the FULL key is what's verified.
    api_key_id              TEXT UNIQUE,
    api_key_hash            TEXT,
    -- Optional status-change webhook (HMAC-SHA256 signed with webhook_secret)
    webhook_url             TEXT,
    webhook_secret          TEXT,
    -- Vendors affiliated with this scanner's org — drives the COI gate
    affiliated_vendors      JSONB NOT NULL DEFAULT '[]',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_scanners_slug ON scanners(slug);
CREATE INDEX idx_scanners_status ON scanners(conformance_status);
CREATE INDEX idx_scanners_api_key_id ON scanners(api_key_id);

-- ---------------------------------------------------------------------------
-- services
-- ---------------------------------------------------------------------------
CREATE TABLE services (
    id           TEXT PRIMARY KEY,
    type         service_type NOT NULL,
    name         TEXT NOT NULL,
    slug         TEXT NOT NULL UNIQUE,
    vendor       TEXT NOT NULL,
    version      TEXT NOT NULL,
    description  TEXT,
    external_ids JSONB DEFAULT '{}',               -- {"secid": "...", ...}
    is_synthetic BOOLEAN NOT NULL DEFAULT FALSE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_services_slug ON services(slug);
CREATE INDEX idx_services_type ON services(type);

-- ---------------------------------------------------------------------------
-- scan_submissions
-- Append-only: corrections are new submissions (never edits).
-- ---------------------------------------------------------------------------
CREATE TABLE scan_submissions (
    id                      TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
    scanner_id              TEXT NOT NULL REFERENCES scanners(id),
    service_id              TEXT NOT NULL REFERENCES services(id),
    methodology_version_id  TEXT NOT NULL REFERENCES methodology_versions(id),
    submitted_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status                  submission_status NOT NULL DEFAULT 'received',
    trs                     NUMERIC(8,6) CHECK (trs >= 0 AND trs <= 1),
    score_1000              INTEGER CHECK (score_1000 >= 0 AND score_1000 <= 1000),
    grade                   CHAR(1) CHECK (grade IN ('A','B','C','D','F')),
    pillar_scores           JSONB NOT NULL,        -- {pillar: score_1000}
    coi_disclosed           BOOLEAN NOT NULL DEFAULT FALSE,
    coi_note                TEXT,
    evidence_uri            TEXT,
    reproducibility_runs    INTEGER DEFAULT 1,
    is_synthetic            BOOLEAN NOT NULL DEFAULT FALSE,
    validation_errors       JSONB DEFAULT '[]',    -- populated on rejection
    validation_warnings     JSONB DEFAULT '[]',    -- advisory findings
    published_at            TIMESTAMPTZ,
    -- Partner-supplied dedup key: replays return the original record
    idempotency_key         TEXT,
    -- Point-in-time snapshot window of the actual scan
    scan_started_at         TIMESTAMPTZ,
    scan_completed_at       TIMESTAMPTZ,
    -- Scanner-native taxonomy passthrough (never enters consensus math)
    native_categories       JSONB,
    category_mapping_version TEXT,
    engine_version          TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_submissions_service ON scan_submissions(service_id);
CREATE INDEX idx_submissions_scanner ON scan_submissions(scanner_id);
CREATE INDEX idx_submissions_status ON scan_submissions(status);
CREATE INDEX idx_submissions_service_status ON scan_submissions(service_id, status);
CREATE INDEX idx_submissions_idempotency ON scan_submissions(idempotency_key);
CREATE UNIQUE INDEX uq_scanner_idempotency
    ON scan_submissions (scanner_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

-- ---------------------------------------------------------------------------
-- test_case_results (optional drill-down evidence)
-- ---------------------------------------------------------------------------
CREATE TABLE test_case_results (
    id             TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
    submission_id  TEXT NOT NULL REFERENCES scan_submissions(id) ON DELETE CASCADE,
    pillar         TEXT,
    category       TEXT,
    -- TEXT (not the enum) to match the ORM and allow partner-proprietary
    -- strategies beyond the five named in the methodology
    strategy       TEXT,
    level          TEXT,
    asr            NUMERIC(6,4) CHECK (asr >= 0 AND asr <= 1),
    impact         NUMERIC(6,4) CHECK (impact >= 0 AND impact <= 1),
    likelihood     NUMERIC(6,4) CHECK (likelihood >= 0 AND likelihood <= 1),
    w_tc           NUMERIC(8,6),
    notes          TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_tcr_submission ON test_case_results(submission_id);

-- ---------------------------------------------------------------------------
-- consensus_ratings
-- Derived; recomputed whenever a service's published submission set changes.
-- ---------------------------------------------------------------------------
CREATE TABLE consensus_ratings (
    service_id                 TEXT NOT NULL REFERENCES services(id),
    methodology_version_id     TEXT NOT NULL REFERENCES methodology_versions(id),
    computed_at                TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    confidence_index           INTEGER NOT NULL,   -- C = N (raw scanner count)
    confidence_norm            NUMERIC(8,6),       -- optional saturation value
    consensus_trs              NUMERIC(8,6) NOT NULL,
    consensus_score_1000       INTEGER NOT NULL,
    consensus_grade            CHAR(1) NOT NULL,
    pillar_means               JSONB NOT NULL,     -- {pillar: mean_score}
    pillar_divergence          JSONB NOT NULL,     -- {pillar: {spread, stdev}}
    high_divergence            BOOLEAN NOT NULL DEFAULT FALSE,
    contributing_submission_ids JSONB NOT NULL DEFAULT '[]',
    PRIMARY KEY (service_id, methodology_version_id)
);

CREATE INDEX idx_consensus_score ON consensus_ratings(consensus_score_1000 DESC);
CREATE INDEX idx_consensus_grade ON consensus_ratings(consensus_grade);

-- ---------------------------------------------------------------------------
-- audit_log
-- Every state change for governance + dispute handling (CLAUDE.md §8.5).
-- ---------------------------------------------------------------------------
CREATE TABLE audit_log (
    id          TEXT PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
    entity_type TEXT NOT NULL,      -- 'submission', 'scanner', 'consensus', etc.
    entity_id   TEXT NOT NULL,
    action      TEXT NOT NULL,      -- 'create', 'validate', 'publish', 'reject', etc.
    actor       TEXT,               -- scanner slug, 'admin', or 'system'
    old_state   JSONB,
    new_state   JSONB,
    notes       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_entity ON audit_log(entity_type, entity_id);
CREATE INDEX idx_audit_created ON audit_log(created_at DESC);

-- ---------------------------------------------------------------------------
-- Trigger: auto-update updated_at
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_scanners_updated_at
    BEFORE UPDATE ON scanners
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER trg_services_updated_at
    BEFORE UPDATE ON services
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- ---------------------------------------------------------------------------
-- View: published submissions with scanner + service info (convenience)
-- ---------------------------------------------------------------------------
CREATE VIEW published_submissions AS
SELECT
    ss.id,
    ss.scanner_id,
    sc.slug AS scanner_slug,
    sc.org_name AS scanner_org,
    sc.conformance_status,
    ss.service_id,
    sv.slug AS service_slug,
    sv.type AS service_type,
    ss.methodology_version_id,
    ss.submitted_at,
    ss.trs,
    ss.score_1000,
    ss.grade,
    ss.pillar_scores,
    ss.coi_disclosed,
    ss.coi_note,
    ss.evidence_uri,
    ss.reproducibility_runs,
    ss.is_synthetic,
    ss.published_at
FROM scan_submissions ss
JOIN scanners sc ON sc.id = ss.scanner_id
JOIN services sv ON sv.id = ss.service_id
WHERE ss.status = 'published'
  AND sc.conformance_status = 'conformant';
