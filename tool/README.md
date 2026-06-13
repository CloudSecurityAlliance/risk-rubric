# RiskRubric V2 — Database & Aggregation Tool

FastAPI + PostgreSQL backend that ingests partner scan submissions, validates
them against the V2 conformance gates, and computes the consensus layer the
website serves. Consensus math lives in one pure module (`consensus.py`) with
no I/O.

Partner-facing documentation lives in [`../partner-kit/PARTNER_GUIDE.md`](../partner-kit/PARTNER_GUIDE.md).

## Run locally

```bash
cd tool
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Postgres (or skip and use the Docker stack below)
createdb riskrubric
export RR_DATABASE_URL=postgresql://riskrubric_user:riskrubric_secret@localhost:5432/riskrubric

# Seed synthetic data (recomputes consensus through consensus.py)
RR_SEED_DEV_KEYS=1 .venv/bin/python seed_synthetic.py   # prints dev API keys ONCE

.venv/bin/uvicorn app.main:app --port 8006 --reload
```

* Site (Prototype A): http://localhost:8006/
* Interactive API docs: http://localhost:8006/docs
* Methodology PDFs: http://localhost:8006/downloads/
* Outside Docker the app falls back to serving the prototype/docs straight from the repo.

Docker: `docker build -f tool/Dockerfile -t csa-riskrubric .` from the repo root
(bakes Prototype A at `/`, legacy at `/legacy`, PDFs at `/downloads`; port 8006).

## Environment

| Var | Default | Purpose |
|---|---|---|
| `RR_DATABASE_URL` | local postgres DSN | SQLAlchemy connection |
| `RR_ADMIN_API_KEY` | `change-me-admin-key` | **Must** be overridden in prod |
| `RR_SEED_DEV_KEYS` | unset | `1` → seed prints per-scanner dev keys |
| `RR_PORT` / `RR_LOG_LEVEL` | 8006 / INFO | |

## How to add a scanner

1. Insert the Scanner row (or add to `mock/scanners.json` + reseed for dev):
   slug, org_name, display_name (`"RiskRubric scanner powered by <Org>"`),
   `covered_service_types`, `conformance_status='conformant'`,
   `affiliated_vendors` (drives the COI gate), optional `webhook_url`/`webhook_secret`.
2. Issue its API key — shown once, only the bcrypt hash is stored:
   ```bash
   python tool/manage_keys.py issue <scanner-slug>            # or --env dev
   # or via API: POST /api/admin/scanners/{slug}/keys  (X-Admin-Key)
   ```
3. Deliver the `rrk_live_…` key to the partner over a secure channel.

`manage_keys.py list` / `revoke <slug>` for inventory and revocation.
Suspension: `POST /api/admin/scanners/{slug}/suspend` — removes the scanner's
published scores from consensus immediately (auto-recompute) with audit trail.

## How a submission flows

```
partner POST /api/submissions (Bearer rrk_…)
  → validation gates (crud._validate_submission): pillars in range, TRS in range,
    known methodology version, service-type coverage, COI disclosure,
    TRS↔pillar polarity consistency (±0.25)
  → clean: 201 status=received      → invalid: 422, stored as rejected (append-only)
admin POST /api/admin/submissions/{id}/validate   (human review)
admin POST /api/admin/submissions/{id}/publish    → consensus recomputed, site updated
```

State machine is enforced (`crud.ALLOWED_TRANSITIONS`); illegal transitions → 409.
Batch ingestion: `POST /api/submissions/batch` (≤500/call, per-item results,
idempotency keys make retries safe). Status webhooks fire on every transition
when the scanner has a `webhook_url` (HMAC-SHA256 signed; best-effort).

## How consensus recomputes

`crud.recompute_consensus(service_id, methodology_version_id)` runs on publish,
withdraw-from-published, scanner suspension/reinstatement, and the admin
recompute endpoint. It selects published submissions from conformant scanners
for that exact methodology version and calls `consensus.compute_consensus`
(per-pillar arithmetic mean → weighted composite → grade; confidence = N;
divergence = per-pillar max−min spread, flag >150). Never mixes methodology
versions. Pillar weights are validated to sum to 1.0.

## Tests

```bash
.venv/bin/python -m pytest tests/ -q
```

* `tests/test_consensus.py` — pure math (grades, divergence, penalty, consensus)
* `tests/test_exchange.py` — end-to-end API on SQLite: auth/key format, all
  validation gates, idempotency, batch, lifecycle state machine,
  suspension-triggered recompute, key issuance/rotation

## Schema & migrations

`schema.sql` is the documented DDL (kept in sync with the ORM, which owns the
schema via `create_all`). Existing deployments apply `migrations/*.sql` in
order — `001_partner_exchange.sql` adds the data-exchange columns.

`generate_schema.py` regenerates `../methodology.schema.json` from the live
methodology version record so the public download never drifts from the math.
