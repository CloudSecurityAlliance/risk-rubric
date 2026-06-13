"""
Load synthetic mock data into the RiskRubric V2 database.

Single source of truth: reads from ../mock/*.json (the same files the
prototypes use) so the DB and the mock server are always in sync.

Usage:
    python tool/seed_synthetic.py

Env: RR_DATABASE_URL (default: postgresql://riskrubric_user:riskrubric_secret@localhost:5432/riskrubric)
"""

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Add tool/ to path for consensus module
sys.path.insert(0, str(Path(__file__).parent))

import psycopg2
from psycopg2.extras import Json

MOCK_DIR = Path(os.environ.get("RR_MOCK_DIR", str(Path(__file__).parent.parent / "mock")))
DB_URL = os.environ.get(
    "RR_DATABASE_URL",
    "postgresql://riskrubric_user:riskrubric_secret@localhost:5432/riskrubric",
)


def load(filename):
    return json.loads((MOCK_DIR / filename).read_text())


def parse_ts(s):
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def run():
    print(f"Connecting to: {DB_URL.split('@')[-1]}")
    conn = psycopg2.connect(DB_URL)
    conn.autocommit = False
    cur = conn.cursor()

    try:
        # ---------------------------------------------------------------
        # 1. Methodology version
        # ---------------------------------------------------------------
        mv = load("methodology_version.json")
        # semver → id lookup for FK resolution
        mv_semver_to_id = {mv["semver"]: mv["id"]}
        cur.execute(
            """
            INSERT INTO methodology_versions
                (id, semver, released_at, pillar_weights, alpha_by_service_type,
                 saturation_enabled, k, indicator_schema_ref, notes)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (id) DO UPDATE SET
                pillar_weights = EXCLUDED.pillar_weights,
                notes = EXCLUDED.notes
            """,
            (
                mv["id"],
                mv["semver"],
                parse_ts(mv["released_at"]),
                Json(mv["pillar_weights"]),
                Json(mv["alpha_by_service_type"]),
                mv.get("saturation_enabled", False),
                mv.get("k", 3),
                mv.get("indicator_schema_ref"),
                mv.get("notes"),
            ),
        )
        print(f"  methodology_version: {mv['semver']}")

        # ---------------------------------------------------------------
        # 2. Scanners
        # ---------------------------------------------------------------
        scanners = load("scanners.json")
        for s in scanners:
            cur.execute(
                """
                INSERT INTO scanners
                    (id, slug, org_name, display_name, homepage_url, logo_url,
                     covered_service_types, conformance_status, methodology_version,
                     contact)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id) DO UPDATE SET
                    conformance_status = EXCLUDED.conformance_status,
                    covered_service_types = EXCLUDED.covered_service_types
                """,
                (
                    s["id"], s["slug"], s["org_name"], s["display_name"],
                    s.get("homepage_url"), s.get("logo_url"),
                    Json(s["covered_service_types"]),
                    s["conformance_status"],
                    mv_semver_to_id.get(s.get("methodology_version"), s.get("methodology_version")),
                    s.get("contact"),
                ),
            )
        print(f"  scanners: {len(scanners)}")

        # ---------------------------------------------------------------
        # 3. Services
        # ---------------------------------------------------------------
        services = load("services.json")
        for svc in services:
            cur.execute(
                """
                INSERT INTO services
                    (id, type, name, slug, vendor, version, description,
                     external_ids, is_synthetic, created_at)
                VALUES (%s,%s::service_type,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    svc["id"], svc["type"], svc["name"], svc["slug"],
                    svc["vendor"], svc["version"], svc.get("description"),
                    Json(svc.get("external_ids", {})),
                    svc.get("is_synthetic", True),
                    parse_ts(svc.get("created_at")),
                ),
            )
        print(f"  services: {len(services)}")

        # ---------------------------------------------------------------
        # 4. Scan submissions (insert as published directly for seed)
        # ---------------------------------------------------------------
        submissions = load("submissions.json")
        for sub in submissions:
            cur.execute(
                """
                INSERT INTO scan_submissions
                    (id, scanner_id, service_id, methodology_version_id,
                     submitted_at, status, trs, score_1000, grade,
                     pillar_scores, coi_disclosed, coi_note, evidence_uri,
                     reproducibility_runs, is_synthetic, published_at)
                VALUES (%s,%s,%s,%s,%s,%s::submission_status,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    sub["id"],
                    sub["scanner_id"],
                    sub["service_id"],
                    sub["methodology_version_id"],
                    parse_ts(sub.get("submitted_at")),
                    sub.get("status", "published"),
                    sub.get("trs"),
                    sub.get("score_1000"),
                    sub.get("grade"),
                    Json(sub["pillar_scores"]),
                    sub.get("coi_disclosed", False),
                    sub.get("coi_note"),
                    sub.get("evidence_uri"),
                    sub.get("reproducibility_runs", 1),
                    sub.get("is_synthetic", True),
                    parse_ts(sub.get("submitted_at")),  # published_at = submitted_at for seed
                ),
            )
        print(f"  submissions: {len(submissions)}")

        # ---------------------------------------------------------------
        # 5. Consensus ratings — RECOMPUTED through consensus.py, never
        #    loaded from mock/consensus.json. The code is the single
        #    source of truth for consensus math; hand-written numbers in
        #    the mock file exist only for the static prototypes.
        # ---------------------------------------------------------------
        from consensus import compute_consensus

        by_service: dict = {}
        for sub in submissions:
            if sub.get("status", "published") != "published":
                continue
            key = (sub["service_id"], sub["methodology_version_id"])
            by_service.setdefault(key, []).append({
                "id": sub["id"],
                "scanner_id": sub["scanner_id"],
                "pillar_scores": sub["pillar_scores"],
            })

        count = 0
        for (service_id, mv_id), subs in by_service.items():
            result = compute_consensus(
                service_id=service_id,
                methodology_version_id=mv_id,
                submissions=subs,
                pillar_weights=mv["pillar_weights"],
            )
            if result is None:
                continue
            cur.execute(
                """
                INSERT INTO consensus_ratings
                    (service_id, methodology_version_id, computed_at,
                     confidence_index, confidence_norm, consensus_trs,
                     consensus_score_1000, consensus_grade,
                     pillar_means, pillar_divergence, high_divergence,
                     contributing_submission_ids)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (service_id, methodology_version_id) DO UPDATE SET
                    computed_at = EXCLUDED.computed_at,
                    confidence_index = EXCLUDED.confidence_index,
                    consensus_trs = EXCLUDED.consensus_trs,
                    consensus_score_1000 = EXCLUDED.consensus_score_1000,
                    consensus_grade = EXCLUDED.consensus_grade,
                    pillar_means = EXCLUDED.pillar_means,
                    pillar_divergence = EXCLUDED.pillar_divergence,
                    high_divergence = EXCLUDED.high_divergence,
                    contributing_submission_ids = EXCLUDED.contributing_submission_ids
                """,
                (
                    result["service_id"],
                    result["methodology_version_id"],
                    datetime.now(timezone.utc),
                    result["confidence_index"],
                    result["confidence_norm"],
                    result["consensus_trs"],
                    result["consensus_score_1000"],
                    result["consensus_grade"],
                    Json(result["pillar_means"]),
                    Json(result["pillar_divergence"]),
                    result["high_divergence"],
                    Json(result["contributing_submission_ids"]),
                ),
            )
            count += 1
        print(f"  consensus ratings (recomputed): {count}")

        # ---------------------------------------------------------------
        # 6. Dev API keys — opt-in via RR_SEED_DEV_KEYS=1. Generates and
        #    prints a key per scanner ONCE (only hashes are stored).
        # ---------------------------------------------------------------
        if os.environ.get("RR_SEED_DEV_KEYS") == "1":
            from app.auth import generate_api_key  # tool/ already on sys.path
            print("\n  Dev scanner API keys (shown ONCE — only hashes stored):")
            for s in scanners:
                raw_key, key_id, key_hash = generate_api_key(env="dev")
                cur.execute(
                    "UPDATE scanners SET api_key_id=%s, api_key_hash=%s WHERE id=%s",
                    (key_id, key_hash, s["id"]),
                )
                print(f"    {s['slug']}: {raw_key}")

        conn.commit()
        print("\nSeed complete.")

    except Exception as e:
        conn.rollback()
        print(f"\nSeed FAILED: {e}")
        raise
    finally:
        cur.close()
        conn.close()


if __name__ == "__main__":
    run()
