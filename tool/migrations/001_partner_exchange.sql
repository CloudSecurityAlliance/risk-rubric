-- Migration 001: Partner data-exchange upgrade (June 2026)
--
-- Adds: key-ID-indexed scanner auth, webhooks, COI affiliations,
-- submission idempotency, scan-window snapshots, native-category
-- passthrough, and validation warnings.
--
-- Apply to deployments created from the original schema.sql.
-- Fresh installs: schema.sql already includes all of this.

BEGIN;

-- Scanner: key lookup + webhooks + COI affiliations
ALTER TABLE scanners ADD COLUMN IF NOT EXISTS api_key_id TEXT UNIQUE;
ALTER TABLE scanners ADD COLUMN IF NOT EXISTS webhook_url TEXT;
ALTER TABLE scanners ADD COLUMN IF NOT EXISTS webhook_secret TEXT;
ALTER TABLE scanners ADD COLUMN IF NOT EXISTS affiliated_vendors JSONB NOT NULL DEFAULT '[]'::jsonb;
CREATE INDEX IF NOT EXISTS idx_scanners_api_key_id ON scanners (api_key_id);

-- Submissions: idempotency, snapshot window, native categories, warnings
ALTER TABLE scan_submissions ADD COLUMN IF NOT EXISTS validation_warnings JSONB DEFAULT '[]'::jsonb;
ALTER TABLE scan_submissions ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE scan_submissions ADD COLUMN IF NOT EXISTS scan_started_at TIMESTAMPTZ;
ALTER TABLE scan_submissions ADD COLUMN IF NOT EXISTS scan_completed_at TIMESTAMPTZ;
ALTER TABLE scan_submissions ADD COLUMN IF NOT EXISTS native_categories JSONB;
ALTER TABLE scan_submissions ADD COLUMN IF NOT EXISTS category_mapping_version TEXT;
ALTER TABLE scan_submissions ADD COLUMN IF NOT EXISTS engine_version TEXT;
CREATE INDEX IF NOT EXISTS idx_submissions_idempotency ON scan_submissions (idempotency_key);
-- Unique per scanner (NULLs exempt, matching the ORM constraint semantics)
CREATE UNIQUE INDEX IF NOT EXISTS uq_scanner_idempotency
    ON scan_submissions (scanner_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL;

COMMIT;
