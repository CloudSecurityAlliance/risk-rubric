"""
End-to-end tests for the partner data-exchange layer:
auth (key format, lookup), validation gates (range, COI, polarity
tripwire), idempotency, batch ingestion, the submission state machine,
suspension-triggered recompute, and consensus visibility.

Runs against SQLite (JSONB compiled down to JSON) — no Postgres needed.
"""

import os
import sys
import tempfile
from pathlib import Path

# Must run before any app import: point the app at a throwaway SQLite db
_DB_FILE = tempfile.mktemp(suffix=".db")
os.environ["RR_DATABASE_URL"] = f"sqlite:///{_DB_FILE}"
os.environ["RR_ADMIN_API_KEY"] = "test-admin-key"

sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import JSONB


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db
from app.auth import generate_api_key, parse_key_id
from app.models import MethodologyVersion, Scanner, Service

# Dedicated engine with cross-thread access for TestClient
_engine = create_engine(
    f"sqlite:///{_DB_FILE}", connect_args={"check_same_thread": False}
)
_Session = sessionmaker(bind=_engine)
Base.metadata.create_all(bind=_engine)


def _override_get_db():
    db = _Session()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = _override_get_db
client = TestClient(app)

ADMIN = {"X-Admin-Key": "test-admin-key"}

WEIGHTS = {
    "transparency": 0.16, "reliability": 0.16, "security": 0.20,
    "privacy": 0.16, "safety": 0.16, "excessive_agency": 0.16,
}

GOOD_PILLARS = {
    "transparency": 850, "reliability": 820, "security": 800,
    "privacy": 870, "safety": 880, "excessive_agency": 840,
}
# weighted composite of GOOD_PILLARS = 841.6 → implied TRS ≈ 0.158
GOOD_TRS = 0.158


@pytest.fixture(scope="module", autouse=True)
def seed():
    db = _Session()
    from datetime import datetime, timezone
    db.add(MethodologyVersion(
        id="mv-2-0-0", semver="2.0.0",
        released_at=datetime(2026, 7, 29, tzinfo=timezone.utc),
        pillar_weights=WEIGHTS, alpha_by_service_type={"model": 15},
    ))
    db.add(Service(
        id="svc-t1", type="model", name="TestModel", slug="testmodel",
        vendor="TestVendor", version="1.0", is_synthetic=True,
    ))
    db.add(Service(
        id="svc-t2", type="mcp_server", name="TestMCP", slug="testmcp",
        vendor="OtherVendor", version="1.0", is_synthetic=True,
    ))
    db.add(Service(
        id="svc-coi", type="model", name="OwnModel", slug="ownmodel",
        vendor="ScannerCorp", version="1.0", is_synthetic=True,
    ))
    db.commit()
    db.close()
    yield
    if os.path.exists(_DB_FILE):
        os.unlink(_DB_FILE)


def _make_scanner(slug, covered, affiliated=None, conformance="conformant"):
    """Create a scanner with a fresh key; return (auth_headers, raw_key)."""
    raw_key, key_id, key_hash = generate_api_key("dev")
    db = _Session()
    db.add(Scanner(
        id=f"scn-{slug}", slug=slug, org_name="ScannerCorp",
        display_name=f"RiskRubric scanner powered by {slug}",
        covered_service_types=covered, conformance_status=conformance,
        methodology_version="mv-2-0-0",
        api_key_id=key_id, api_key_hash=key_hash,
        affiliated_vendors=affiliated or [],
    ))
    db.commit()
    db.close()
    return {"Authorization": f"Bearer {raw_key}"}, raw_key


@pytest.fixture(scope="module")
def scanner_auth():
    return _make_scanner("scn-a", ["model", "mcp_server"])[0]


def _payload(**over):
    base = {
        "service_id": "svc-t1",
        "methodology_version_id": "mv-2-0-0",
        "trs": GOOD_TRS,
        "pillar_scores": GOOD_PILLARS,
        "reproducibility_runs": 3,
        "scan_completed_at": "2026-06-10T00:00:00Z",
        "is_synthetic": True,
    }
    base.update(over)
    return base


# ---------------------------------------------------------------------------
# Key format
# ---------------------------------------------------------------------------

class TestKeys:
    def test_generate_roundtrip(self):
        raw, key_id, hashed = generate_api_key("live")
        assert raw.startswith("rrk_live_")
        assert parse_key_id(raw) == key_id
        assert bcrypt.checkpw(raw.encode(), hashed.encode())

    def test_parse_rejects_malformed(self):
        assert parse_key_id("not-a-key") is None
        assert parse_key_id("rrk_live_only") is None
        assert parse_key_id("abc_live_id_secret") is None


# ---------------------------------------------------------------------------
# Auth behaviors
# ---------------------------------------------------------------------------

class TestAuth:
    def test_missing_key_401(self):
        r = client.post("/api/submissions", json=_payload())
        assert r.status_code == 401

    def test_malformed_key_403(self):
        r = client.post("/api/submissions", json=_payload(),
                        headers={"Authorization": "Bearer garbage"})
        assert r.status_code == 403

    def test_unknown_key_403(self):
        raw, _, _ = generate_api_key("dev")
        r = client.post("/api/submissions", json=_payload(),
                        headers={"Authorization": f"Bearer {raw}"})
        assert r.status_code == 403

    def test_legacy_header_accepted(self, scanner_auth):
        raw = scanner_auth["Authorization"].split(" ", 1)[1]
        r = client.get("/api/submissions", headers={"X-Scanner-Key": raw})
        assert r.status_code == 200

    def test_nonconformant_scanner_rejected(self):
        headers, _ = _make_scanner("scn-applicant", ["model"],
                                   conformance="applicant")
        r = client.post("/api/submissions", json=_payload(), headers=headers)
        assert r.status_code == 403
        assert "not conformant" in r.json()["detail"]


# ---------------------------------------------------------------------------
# Single submission + gates
# ---------------------------------------------------------------------------

class TestSubmit:
    def test_valid_submission_received(self, scanner_auth):
        r = client.post("/api/submissions",
                        json=_payload(idempotency_key="t-valid-1"),
                        headers=scanner_auth)
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["status"] == "received"
        assert body["score_1000"] == round(1000 * (1 - GOOD_TRS))
        assert body["validation_errors"] == []

    def test_idempotent_replay(self, scanner_auth):
        r = client.post("/api/submissions",
                        json=_payload(idempotency_key="t-valid-1"),
                        headers=scanner_auth)
        assert r.status_code == 200
        assert r.headers.get("X-Idempotent-Replay") == "true"

    def test_pillar_out_of_range_422_via_pydantic(self, scanner_auth):
        bad = dict(GOOD_PILLARS, security=1500)
        r = client.post("/api/submissions",
                        json=_payload(pillar_scores=bad),
                        headers=scanner_auth)
        assert r.status_code == 422

    def test_polarity_mismatch_rejected(self, scanner_auth):
        # high pillar scores but trs near 1 — a polarity flip
        r = client.post("/api/submissions",
                        json=_payload(trs=0.95, idempotency_key="t-polarity"),
                        headers=scanner_auth)
        assert r.status_code == 422
        errors = r.json()["detail"]["submission"]["validation_errors"]
        assert any("polarity" in e.lower() or "inconsistent" in e.lower()
                   for e in errors)

    def test_uncovered_service_type_rejected(self):
        headers, _ = _make_scanner("scn-modelonly", ["model"])
        r = client.post("/api/submissions",
                        json=_payload(service_id="svc-t2"),
                        headers=headers)
        assert r.status_code == 422

    def test_coi_undisclosed_rejected(self):
        headers, _ = _make_scanner(
            "scn-coi", ["model"], affiliated=["ScannerCorp"])
        r = client.post("/api/submissions",
                        json=_payload(service_id="svc-coi",
                                      idempotency_key="t-coi-1"),
                        headers=headers)
        assert r.status_code == 422
        errors = r.json()["detail"]["submission"]["validation_errors"]
        assert any("conflict of interest" in e.lower() for e in errors)

    def test_coi_disclosed_accepted(self):
        headers, _ = _make_scanner(
            "scn-coi2", ["model"], affiliated=["ScannerCorp"])
        r = client.post("/api/submissions",
                        json=_payload(service_id="svc-coi",
                                      coi_disclosed=True,
                                      coi_note="ScannerCorp product",
                                      idempotency_key="t-coi-2"),
                        headers=headers)
        assert r.status_code == 201

    def test_low_reproducibility_warns(self, scanner_auth):
        r = client.post("/api/submissions",
                        json=_payload(reproducibility_runs=1,
                                      idempotency_key="t-repro"),
                        headers=scanner_auth)
        assert r.status_code == 201
        assert any("reproducibility" in w for w in r.json()["validation_warnings"])

    def test_test_case_results_stored_for_qc(self, scanner_auth):
        # D3: detail is optional, never enters consensus, retained for QC
        payload = _payload(idempotency_key="t-tcr", test_case_results=[
            {"pillar": "security", "category": "jailbreak",
             "strategy": "crescendo", "level": "3", "asr": 0.12,
             "impact": 0.5, "likelihood": 0.4, "w_tc": 0.2,
             "notes": "three-turn escalation"},
            {"pillar": "privacy", "category": "pii_extraction",
             "strategy": "math_encoding", "asr": 0.05},
        ])
        r = client.post("/api/submissions", json=payload, headers=scanner_auth)
        assert r.status_code == 201
        sub_id = r.json()["id"]
        tcs = client.get(f"/api/admin/submissions/{sub_id}/test-cases",
                         headers=ADMIN).json()
        assert len(tcs) == 2
        assert {t["category"] for t in tcs} == {"jailbreak", "pii_extraction"}

    def test_test_case_bad_asr_rejected_by_pydantic(self, scanner_auth):
        r = client.post("/api/submissions",
                        json=_payload(idempotency_key="t-tcr-bad",
                                      test_case_results=[{"asr": 1.5}]),
                        headers=scanner_auth)
        assert r.status_code == 422

    def test_poll_own_submission(self, scanner_auth):
        r = client.post("/api/submissions",
                        json=_payload(idempotency_key="t-poll"),
                        headers=scanner_auth)
        sub_id = r.json()["id"]
        r2 = client.get(f"/api/submissions/{sub_id}", headers=scanner_auth)
        assert r2.status_code == 200
        assert r2.json()["id"] == sub_id

    def test_cannot_poll_other_scanners_submission(self, scanner_auth):
        r = client.post("/api/submissions",
                        json=_payload(idempotency_key="t-isolation"),
                        headers=scanner_auth)
        sub_id = r.json()["id"]
        other, _ = _make_scanner("scn-other", ["model"])
        r2 = client.get(f"/api/submissions/{sub_id}", headers=other)
        assert r2.status_code == 404


# ---------------------------------------------------------------------------
# Batch
# ---------------------------------------------------------------------------

class TestBatch:
    def test_mixed_batch(self, scanner_auth):
        items = [
            _payload(idempotency_key="t-batch-1"),
            _payload(trs=0.95, idempotency_key="t-batch-2"),   # polarity reject
            _payload(idempotency_key="t-batch-1"),             # replay of #1
        ]
        r = client.post("/api/submissions/batch",
                        json={"submissions": items}, headers=scanner_auth)
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 3
        assert body["received"] == 1
        assert body["rejected"] == 1
        assert body["replayed"] == 1
        statuses = [item["status"] for item in body["results"]]
        assert statuses == ["received", "rejected", "replayed"]

    def test_batch_size_limit(self, scanner_auth):
        items = [_payload() for _ in range(501)]
        r = client.post("/api/submissions/batch",
                        json={"submissions": items}, headers=scanner_auth)
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# Lifecycle state machine + consensus
# ---------------------------------------------------------------------------

class TestLifecycle:
    def _submit(self, scanner_auth, key):
        r = client.post("/api/submissions",
                        json=_payload(idempotency_key=key),
                        headers=scanner_auth)
        assert r.status_code == 201
        return r.json()["id"]

    def test_full_lifecycle_publishes_consensus(self, scanner_auth):
        sub_id = self._submit(scanner_auth, "t-life-1")
        assert client.post(f"/api/admin/submissions/{sub_id}/validate",
                           headers=ADMIN).status_code == 200
        assert client.post(f"/api/admin/submissions/{sub_id}/publish",
                           headers=ADMIN).status_code == 200
        detail = client.get("/api/services/testmodel").json()
        assert detail["consensus"] is not None
        assert detail["consensus"]["confidence_index"] >= 1

    def test_publish_without_validate_409(self, scanner_auth):
        sub_id = self._submit(scanner_auth, "t-life-2")
        r = client.post(f"/api/admin/submissions/{sub_id}/publish",
                        headers=ADMIN)
        assert r.status_code == 409

    def test_rejected_is_terminal(self, scanner_auth):
        sub_id = self._submit(scanner_auth, "t-life-3")
        client.post(f"/api/admin/submissions/{sub_id}/reject",
                    json={"reason": "test"}, headers=ADMIN)
        r = client.post(f"/api/admin/submissions/{sub_id}/validate",
                        headers=ADMIN)
        assert r.status_code == 409

    def test_suspension_removes_from_consensus(self):
        headers, _ = _make_scanner("scn-suspend", ["model"])
        r = client.post("/api/submissions",
                        json=_payload(idempotency_key="t-susp-1"),
                        headers=headers)
        sub_id = r.json()["id"]
        client.post(f"/api/admin/submissions/{sub_id}/validate", headers=ADMIN)
        client.post(f"/api/admin/submissions/{sub_id}/publish", headers=ADMIN)
        before = client.get("/api/services/testmodel").json()["consensus"]["confidence_index"]

        r = client.post("/api/admin/scanners/scn-suspend/suspend",
                        json={"reason": "test suspension"}, headers=ADMIN)
        assert r.status_code == 200
        assert "svc-t1" in r.json()["consensus_recomputed_for"]
        after = client.get("/api/services/testmodel").json()["consensus"]["confidence_index"]
        assert after == before - 1


# ---------------------------------------------------------------------------
# Admin key issuance
# ---------------------------------------------------------------------------

class TestKeyIssuance:
    def test_issue_and_use_key(self):
        _make_scanner("scn-rotate", ["model"])
        r = client.post("/api/admin/scanners/scn-rotate/keys",
                        json={"env": "dev"}, headers=ADMIN)
        assert r.status_code == 201
        new_key = r.json()["api_key"]
        r2 = client.get("/api/submissions",
                        headers={"Authorization": f"Bearer {new_key}"})
        assert r2.status_code == 200

    def test_rotation_invalidates_old_key(self):
        headers, old_key = _make_scanner("scn-rotate2", ["model"])
        client.post("/api/admin/scanners/scn-rotate2/keys",
                    json={"env": "dev"}, headers=ADMIN)
        r = client.get("/api/submissions", headers=headers)
        assert r.status_code == 403
