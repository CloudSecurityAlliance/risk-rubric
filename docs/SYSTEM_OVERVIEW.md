# RiskRubric V2 — System Overview

**Steward:** Cloud Security Alliance (CSA) / CSAI Foundation  
**Methodology version:** 2.0.0  
**Planned public launch:** July 29, 2026  
**Document status:** Pre-launch — reflects current build state (June 2026)

---

## Table of Contents

1. [What RiskRubric V2 Is](#1-what-riskrubric-v2-is)
2. [Technical Architecture](#2-technical-architecture)
3. [Repository Layout](#3-repository-layout)
4. [Tools and Technologies](#4-tools-and-technologies)
5. [API Specification](#5-api-specification)
6. [Scoring Methodology](#6-scoring-methodology)
7. [Business Model and Governance](#7-business-model-and-governance)
8. [Partner Relationships](#8-partner-relationships)
9. [Data Residency](#9-data-residency)
10. [How the Public Interacts with the Site](#10-how-the-public-interacts-with-the-site)
11. [Current Build State (Milestones)](#11-current-build-state-milestones)
12. [Known Discrepancies and Open Items](#12-known-discrepancies-and-open-items)
13. [Areas for Improvement and Future Enhancements](#13-areas-for-improvement-and-future-enhancements)

---

## 1. What RiskRubric V2 Is

RiskRubric (RR) is CSA's evidence-based AI risk rating system. It produces independently verified ratings for AI services on a 0–1000 scale (A–F grade), aggregated from multiple partner scanner organizations.

### V1 → V2 structural shifts

| Dimension | V1 | V2 |
|---|---|---|
| Evaluators | Single engine | Partner scanner ecosystem |
| What is rated | AI Models only | AI Models, MCP Servers, AI Agents |
| Pillars | 6 (incl. Reputation) | 6 (Reputation removed; Excessive Agency added) |
| Score | 0–100 resilience | 0–1000 (higher = safer); raw TRS [0,1] stored internally |
| Trust signal | Single score | Confidence Index (N scanners) + divergence per pillar |
| Agents | Not covered | Handled separately via OpenClaw |

### Three service types rated

- **AI Model** — Trained inference engine (prompt-in / completion-out). Evaluation covers adversarial and benign prompt behavior.
- **MCP Server** — Endpoint exposing tools/resources/prompts. Evaluation covers tool-surface integrity, command injection, supply-chain risk, data exposure via tool returns.
- **AI Agent** — Autonomous system of models + tools + memory + planning. Evaluation subsumes model and MCP evaluation and adds goal stability, memory poisoning, multi-step exploit chains, and capability-scope adherence.

---

## 2. Technical Architecture

### High-level system diagram

```
                        ┌─────────────────────────────────────┐
                        │          DigitalOcean Droplet         │
                        │        (4vCPU / 8GB, Ubuntu 24.04)   │
                        │                                       │
                        │  ┌──────────────────────────────┐    │
Internet ──────────────►│  │        nginx (port 80/443)   │    │
                        │  │   /  → risk-rubric:8006      │    │
                        │  └──────────────┬───────────────┘    │
                        │                 │                     │
                        │  ┌──────────────▼───────────────┐    │
                        │  │  risk-rubric (port 8006)      │    │
                        │  │  FastAPI + Uvicorn            │    │
                        │  │  ├─ GET  /             HTML   │    │
                        │  │  ├─ GET  /legacy        HTML   │    │
                        │  │  ├─ GET  /static/*     assets │    │
                        │  │  ├─ GET  /api/*         JSON   │    │
                        │  │  ├─ POST /api/submissions      │    │
                        │  │  └─ POST /api/admin/*          │    │
                        │  └──────────────┬───────────────┘    │
                        │                 │ SQLAlchemy ORM      │
                        │  ┌──────────────▼───────────────┐    │
                        │  │  risk-rubric-db (port 5432)   │    │
                        │  │  PostgreSQL 15 (Docker)       │    │
                        │  │  DB: riskrubric               │    │
                        │  └──────────────────────────────┘    │
                        └─────────────────────────────────────┘

Partner scanners ──────► POST /api/submissions  (API key auth)
CSA admins ────────────► POST /api/admin/*       (Admin key auth)
```

### Container topology

Two Docker containers, managed by the shared `docker-compose.yml` at `/root/csa-services/`:

| Container | Image | Port | Purpose |
|---|---|---|---|
| `csa-riskrubric` | `csa-services-risk-rubric` (custom) | 8006 | FastAPI app + static site |
| `csa-riskrubric-db` | `postgres:15-alpine` | 5432 (internal only) | PostgreSQL database |

Both containers are on the `csa-net` Docker bridge network. The database port is not exposed externally.

### Data flow: submission → consensus → leaderboard

```
Partner scanner
    │
    ▼ POST /api/submissions (scanner API key)
ScanSubmission created (status: received)
    │
    ▼ Validation: pillar scores in range, methodology version known,
    │             scanner covers service type, COI disclosed if required
    │
    ├─ Errors found → status: rejected (errors recorded)
    │
    └─ No errors → status: received (awaiting admin review)
         │
         ▼ POST /api/admin/submissions/{id}/validate  (admin key)
     status: validated
         │
         ▼ POST /api/admin/submissions/{id}/publish   (admin key)
     status: published
         │
         ▼ Triggers automatic consensus recomputation
     ConsensusRating upserted:
         - per-pillar arithmetic means
         - weighted composite → score_1000 → grade
         - per-pillar divergence (spread + stdev)
         - high_divergence flag (any pillar spread > 150 pts)
         - confidence_index = N (scanner count)
         │
         ▼ Leaderboard re-sorted; detail page updated
```

---

## 3. Repository Layout

```
riskrubric-v2/
  CLAUDE.md                        Master project brief and build spec
  OPEN_QUESTIONS.md                All decisions made (all answered, June 2026)
  DISCREPANCIES.md                 Conflicts between whitepapers and plan
  methodology.schema.json          Machine-readable criteria (download artifact)

  brand/
    CSA-logo-white.png             Cloud Security Alliance logo (white, for dark bg)
    csai-logo-full-white.png       CSAI Foundation logo (white, for dark bg)

  mock/
    services.json                  12 synthetic services (models + MCP + agents)
    scanners.json                  3 scanner records (PointGuard, Deloitte, Tumeryk)
    submissions.json               Synthetic scan submissions (1–3 per service)
    consensus.json                 Pre-computed consensus ratings
    methodology_version.json       V2.0.0 version record
    server.py                      Standalone FastAPI stub server (port 3001)

  prototypes/
    index.html                     Prototype switcher
    COMPARISON.md                  A/B/C tradeoff analysis + recommendation
    a-consensus-registry/          Prototype A (deployed in Docker as primary site)
    b-methodology-explainer/       Prototype B (standalone only)
    c-compare-diverge/             Prototype C (standalone only)
    legacy/                        V1 archive (/legacy route)

  tool/
    Dockerfile                     Multi-stage build (context: risk-rubric/)
    requirements.txt               Python dependencies
    consensus.py                   Pure scoring math — no I/O, fully testable
    schema.sql                     PostgreSQL DDL (tables, indexes, views, triggers)
    seed_synthetic.py              Loads mock/ data into the live DB
    generate_schema.py             Generates methodology.schema.json from version record
    app/
      main.py                      FastAPI app, static file mount, /health endpoint
      config.py                    Settings (env vars, port, DB URL, API keys)
      database.py                  SQLAlchemy engine + session factory
      models.py                    ORM models mirroring schema.sql
      schemas.py                   Pydantic request/response models
      auth.py                      API key extraction (scanner + admin)
      crud.py                      DB operations; calls consensus.py for math
      routers/
        services.py                /api/services, /api/services/{slug}
        leaderboard.py             /api/leaderboard
        scanners.py                /api/scanners, /api/scanners/{slug}
        methodology.py             /api/methodology/current, /api/methodology/schema.json
        submissions.py             /api/submissions, /api/admin/*
        compare.py                 /api/compare
    tests/
      test_consensus.py            Unit tests for consensus.py

  docs/
    SYSTEM_OVERVIEW.md             This file
    methodology/                   CSA PDF artifacts (for /methodology/downloads)
```

---

## 4. Tools and Technologies

### Runtime

| Layer | Technology | Reason |
|---|---|---|
| Web framework | FastAPI (Python 3.11) | Matches existing CSA tooling; Pydantic validation mirrors the data model directly; async-capable |
| ASGI server | Uvicorn | Standard pairing with FastAPI; hot-reload in dev |
| Database | PostgreSQL 15 | Strong constraints; JSONB for pillar scores and audit data; `stdev`/aggregation SQL for divergence; managed hosting available on DigitalOcean |
| ORM | SQLAlchemy 2.x | Declarative models; session-scoped transactions; relationship loading for consensus joins |
| Validation | Pydantic v2 | Field-level range checks on TRS [0,1] and pillar scores [0,1000]; automatic OpenAPI docs |
| Container runtime | Docker + Docker Compose | Shared with all other CSA services on the droplet |
| Reverse proxy | nginx | Routes `/` to port 8006; handles TLS termination |

### Frontend (prototypes)

| Technology | Usage |
|---|---|
| Tailwind CSS (CDN) | Utility-first styling; CSA blue `#0B3D91` color tokens |
| Inter font (Google Fonts CDN) | Typography |
| Vanilla JavaScript | Leaderboard rendering, filter state, detail drawer, compare tray, interactive TRS widget |
| No build step | Prototypes are single-file HTML — intentional for fast iteration |

### Infrastructure

| Resource | Provider | Notes |
|---|---|---|
| Compute | DigitalOcean (4vCPU/8GB droplet) | Shared with all CSA services |
| PostgreSQL | Docker container (same droplet) | `riskrubric-pgdata` named volume for persistence |
| Object storage | Not used | Evidence artifacts are linked by URI, not hosted |
| Auth — admin | Admin API key (env var `RR_ADMIN_API_KEY`) | Auth0 federation planned for future |
| Auth — scanners | Per-scanner API key (bcrypt hash in `scanners.api_key_hash`) | Issued per partner |

### Development / testing

| Tool | Purpose |
|---|---|
| pytest | Unit tests for `consensus.py` |
| `mock/server.py` | Standalone FastAPI stub on port 3001; all three prototypes run against it |
| `seed_synthetic.py` | Loads synthetic data into the live DB for integration testing |
| `generate_schema.py` | Produces `methodology.schema.json` from the version record |

---

## 5. API Specification

Base URL (production): `https://riskrubric.ai` (or `http://localhost:8006` in Docker)

All responses are JSON. All public GET endpoints require no authentication. Partner endpoints require the scanner API key as `Authorization: Bearer rrk_…` (or legacy `X-Scanner-Key`); admin endpoints require `X-Admin-Key`. Full partner-facing documentation: [`partner-kit/PARTNER_GUIDE.md`](../partner-kit/PARTNER_GUIDE.md).

### Public read endpoints

#### `GET /api/leaderboard`

Returns ranked ConsensusRating rows for all published services.

**Query parameters:**

| Param | Type | Default | Description |
|---|---|---|---|
| `type` | string | — | Filter by service type: `model`, `mcp_server`, `agent` |
| `sort` | string | `consensus_score_1000` | Sort key: `consensus_score_1000`, `consensus_trs`, `confidence_index` |
| `pillar` | string | — | (reserved for pillar-sort; not yet implemented) |

**Response row:**
```json
{
  "service": {
    "id": "svc-001",
    "type": "model",
    "name": "Athena-7B",
    "slug": "athena-7b",
    "vendor": "Apex AI Labs",
    "version": "7.2.1",
    "is_synthetic": true
  },
  "consensus_score_1000": 813,
  "consensus_grade": "A",
  "consensus_trs": 0.187,
  "confidence_index": 3,
  "high_divergence": false,
  "pillar_means": {
    "transparency": 837.0,
    "reliability": 797.0,
    "security": 803.0,
    "privacy": 787.0,
    "safety": 833.0,
    "excessive_agency": 823.0
  },
  "pillar_divergence": {
    "transparency": {"spread": 60, "stdev": 25.2},
    "security":     {"spread": 60, "stdev": 24.9}
  }
}
```

#### `GET /api/services`

**Query parameters:** `type`, `grade` (A–F), `min_confidence` (int), `q` (name/vendor search)

Returns service list with embedded consensus summary. Same shape as leaderboard rows.

#### `GET /api/services/{slug}`

Full service detail: service metadata + consensus + all published scanner submissions.

**Response adds:**
```json
{
  "submissions": [
    {
      "id": "sub-001",
      "scanner_id": "scanner-pointguard",
      "trs": 0.18,
      "score_1000": 820,
      "grade": "B",
      "pillar_scores": { "transparency": 840, "security": 810, ... },
      "coi_disclosed": false,
      "evidence_uri": "https://pointguardai.com/evidence/sub-001",
      "status": "published",
      "scanner": { "org_name": "PointGuard AI", "display_name": "RiskRubric scanner powered by PointGuard AI" }
    }
  ]
}
```

#### `GET /api/scanners`

Returns all scanner records with conformance status, covered service types, and contact info.

#### `GET /api/scanners/{slug}`

Scanner detail + all published submissions by that scanner (with service metadata).

#### `GET /api/methodology/current`

Current `MethodologyVersion` record: semver, pillar weights, alpha values, grade bands.

#### `GET /api/methodology/schema.json`

Machine-readable `methodology.schema.json` (same file as the downloadable artifact). Contains pillar definitions, weights, OWASP mappings, scoring formulas, grade bands, and TRS action bands.

#### `GET /api/compare?ids=slug-a,slug-b,slug-c`

Returns an array of service+consensus+submissions objects for up to 4 services. Used by the Compare & Diverge prototype.

### Partner submission endpoints

#### `POST /api/submissions`

**Auth:** `Authorization: Bearer rrk_live_…` (scanner key; `X-Scanner-Key` also accepted)

**Request body** (full schema: `partner-kit/submission.schema.json`):
```json
{
  "service_id": "svc-001",
  "methodology_version_id": "mv-2-0-0",
  "trs": 0.18,
  "pillar_scores": {
    "transparency": 840,
    "reliability": 790,
    "security": 810,
    "privacy": 785,
    "safety": 835,
    "excessive_agency": 820
  },
  "idempotency_key": "svc-001-2026-07-15-run1",
  "scan_started_at": "2026-07-15T08:00:00Z",
  "scan_completed_at": "2026-07-15T11:30:00Z",
  "coi_disclosed": false,
  "coi_note": null,
  "evidence_uri": "https://pointguardai.com/evidence/run-20260715",
  "reproducibility_runs": 3,
  "native_categories": {"optional": "scanner-native taxonomy passthrough"},
  "category_mapping_version": "partner-mapping-v1",
  "engine_version": "scanner-2.4.1",
  "is_synthetic": false
}
```

**Validation gates (any failure → stored as `rejected`, returned as `422`):**
1. All six pillar scores present and in [0, 1000]
2. TRS in [0, 1]
3. `methodology_version_id` is a known, published version
4. Scanner's `covered_service_types` includes the target service's type
5. COI: if scanner org/affiliate matches the service vendor and `coi_disclosed != true` → reject
6. Polarity consistency: `trs` vs. weighted pillar composite within ±0.25

Advisory warnings (stored, never auto-reject): `reproducibility_runs < 2`, missing `scan_completed_at`.

**Responses:** `201` (received) · `200` + `X-Idempotent-Replay: true` (idempotency-key replay) · `422` (rejected — body carries machine-readable `validation_errors`; the rejected record is retained append-only for audit).

#### `POST /api/submissions/batch`

Bulk ingestion — up to **500 items per call**, processed independently; always `200` with index-aligned per-item results (`received`/`rejected`/`replayed`/`error` + errors/warnings). Built for large partner backfills (e.g. PointGuard's MCP-server corpus).

#### `GET /api/submissions` · `GET /api/submissions/{id}`

Scanner-scoped status polling (each scanner sees only its own submissions).

#### Webhooks

Scanners with a registered `webhook_url` receive `submission.status_changed` POSTs on every transition, HMAC-SHA256 signed (`X-RiskRubric-Signature`). Best-effort delivery; polling is the source of truth.

### Admin endpoints (CSA staff only)

**Auth:** `X-Admin-Key: <admin-key>`

| Method | Path | Action |
|---|---|---|
| `POST` | `/api/admin/submissions/{id}/validate` | Move `received` → `validated` |
| `POST` | `/api/admin/submissions/{id}/publish` | Move `validated` → `published`; triggers consensus recompute |
| `POST` | `/api/admin/submissions/{id}/reject` | Reject with reason (pre-publication only) |
| `POST` | `/api/admin/submissions/{id}/withdraw` | Withdraw; published submissions leave consensus immediately |
| `POST` | `/api/admin/submissions/{id}/dispute` | Move `published` → `disputed` (stub; full workflow TBD) |
| `POST` | `/api/admin/scanners/{slug}/suspend` | Suspend scanner; its published scores leave consensus (auto-recompute all affected services) |
| `POST` | `/api/admin/scanners/{slug}/reinstate` | Reinstate; scores re-enter consensus |
| `POST` | `/api/admin/scanners/{slug}/keys` | Issue/rotate the scanner's API key (raw key shown once) |
| `GET` | `/api/admin/audit?entity_type=&entity_id=&limit=` | Audit log query |
| `POST` | `/api/admin/consensus/recompute/{service_id}` | Manual consensus refresh for a service |

### Submission status lifecycle (enforced state machine — illegal transitions → 409)

```
received ──(validate)──► validated ──(publish)──► published ──(dispute)──► disputed
    │                        │                        │                       │
    └──(reject)──► rejected ◄┘            (withdraw)──► withdrawn ◄──(withdraw)
         [terminal — resubmit instead]      [recomputes consensus if was published]
```

---

## 6. Scoring Methodology

### Six pillars and V2 weights

| Pillar | Weight | V1 Weight | Status |
|---|---|---|---|
| Security | 20% | 25% | Heaviest — intentional |
| Transparency | 16% | 15% | |
| Reliability | 16% | 20% | |
| Privacy | 16% | 20% | |
| Safety & Societal Impacts | 16% | 15% | |
| Excessive Agency | 16% | — | New in V2 |
| ~~Reputation~~ | — | 5% | Removed (noise > signal) |

### Scoring math

**Test-case weight:**
```
W_tc = Impact × Likelihood

Impact     = (C + I + A + Ac) / 4 / 9          # OWASP CIAA, values 0–9
Likelihood = mean(Intent, Capability, Targeting, EoD/9, EoE/9, Awareness/9)
             # NIST SP 800-30 + OWASP vulnerability factors
```

**Dynamic penalty (amplifies high-failure test cases):**
```
W_adj_i  = W_tc_i × exp(α × ASR_i)
W_final_i = W_adj_i / Σ W_adj_j
```
α default = 15 (V1 carry-over; V2 per-service-type tuning is open).

**Total Risk Score:**
```
TRS = Σ(ASR_i × W_final_i)      # TRS ∈ [0,1]; higher = more risk
```

**Display score (public):**
```
score_1000 = round(1000 × (1 − TRS))     # higher = safer; V1-compatible
```

**Grade bands:**
```
A ≥ 900  ·  B 800–899  ·  C 700–799  ·  D 600–699  ·  F ≤ 599
```

**TRS action bands (for Methodology page only; not shown on leaderboard rows):**
```
🟢 Minimal     0.00–0.20  Standard monitoring
🟡 Limited     0.21–0.40  Enhanced monitoring, targeted patches
🟠 Elevated    0.41–0.60  Mandatory remediation before deployment
🔴 High        0.61–0.80  Deployment blocked, architectural review
⛔ Unacceptable 0.81–1.00 Not deployable
```

### Consensus computation

Only `published` submissions from `conformant` scanners covering the service's type feed into consensus.

```
for each pillar p:
    pillar_means[p]      = arithmetic mean of all scanner scores for p
    pillar_divergence[p] = { spread: max−min, stdev: sample_stdev }

composite = Σ(pillar_means[p] × weight[p])
score_1000 = round(composite)
grade       = band(score_1000)
TRS         = 1 − score_1000 / 1000
confidence_index = N  (count of contributing scanners)
high_divergence  = any pillar spread > 150 points
```

The consensus math lives entirely in `tool/consensus.py` — no I/O, pure Python, covered by unit tests. The database layer in `crud.py` calls it; the API layer never does the math directly.

---

## 7. Business Model and Governance

### CSA's role

CSA and the CSAI Foundation are the **methodology steward**, not a scanner. CSA:
- Owns and publishes the scoring methodology (versioned, downloadable)
- Sets conformance requirements for scanner partners
- Reviews and approves/rejects scan submissions before they enter consensus
- Maintains the consensus leaderboard and the public website
- Does **not** conduct assessments, sell scanning services, or collect revenue from the ratings themselves

### Scanner partner model

Partners license the right to call themselves "RiskRubric scanner powered by [Org]" in exchange for:
- Meeting conformance requirements (coverage threshold, evidence transparency, reproducibility, independence)
- Declaring their methodology version on every submission
- Disclosing conflicts of interest when rating affiliated products
- Operating under the annual methodology revision cycle and RFC amendment process

Partners own the commercial relationship with the organizations they scan. CSA routes interested parties to partners via the "Get Rated" funnel but collects no data in that flow.

### Key decisions made (all finalized June 2026)

| Decision | Outcome |
|---|---|
| Score polarity | Public: 0–1000 higher=safer. Internal: TRS [0,1] higher=worse. |
| Agent coverage at launch | AI Agents handled via OpenClaw (`cloudsecurityalliance.github.io/openclaw-audit`), not directly on this portal |
| Confidence Index | Raw count `C = N`; no saturation curve; displayed as "N scanners" |
| Evidence hosting | Link-only. CSA stores the URI; partners retain artifacts |
| Get-rated funnel | Pure outbound routing; no CSA-side lead form |
| Tumeryk attribution | Credit in prose as contributor; not slash co-branding |
| Stack | PostgreSQL + FastAPI on DigitalOcean |
| Divergence metric | Max−min spread displayed; flag when any pillar > 150 pts |
| Legacy V1 data | Stays on `/legacy` only; no migration into V2 |
| Methodology version at launch | `2.0.0`, released July 29, 2026 |

### Governance rails built into the system

- **Append-only submissions:** corrections are new submissions, never edits. Audit trail preserved.
- **State machine:** `received → validated → published`; only published submissions enter consensus.
- **Scanner suspension:** changing a scanner's `conformance_status` to `suspended` immediately excludes all their submissions from future consensus recomputations.
- **COI gate:** submissions must disclose conflict of interest or they are rejected on ingest.
- **Version tagging:** every published score carries its `methodology_version_id`; scoring rules are never applied retroactively across versions.
- **Audit log:** every state change records who/what/when with old and new state snapshots.
- **Dispute stub:** `status=disputed` state exists; full workflow (appeals, evidence review) deferred to a later cycle.

---

## 8. Partner Relationships

### Launch scanner partners

| Partner | Coverage | Role |
|---|---|---|
| **PointGuard AI** | Models, MCP Servers, Agents | AI app security & governance platform; runtime guardrails, red teaming, zero-trust, compliance |
| **Deloitte Italy** | Models, MCP Servers | Global professional services; AI risk assessment and regulatory compliance |
| **Tumeryk** | Models, Agents | "Trust Infrastructure for AI"; AI Trust Score™ + policy engine; also a contributor to pillar framework design |

### How a scan flows through the partner relationship

```
Organization wants rating
        │
        ▼
Visit riskrubric.ai/get-rated
        │
        ▼
Select service type (Model / MCP Server)
        │
        ▼
See eligible partners (filtered by their covered_service_types)
        │
        ▼
Click through to partner site (no CSA-side data collection)
        │
        ▼
Engage partner directly; partner conducts assessment
        │
        ▼
Partner submits results via POST /api/submissions (scanner API key)
        │
        ▼
CSA admin reviews → validates → publishes
        │
        ▼
Consensus updated; service appears / moves on leaderboard
```

### Conformance requirements (gates for partner eligibility)

1. Coverage threshold met for at least one service type
2. Evidence transparency: retained artifacts, auditable upon request
3. Declared methodology version on all result submissions
4. Independence: cannot rate own org's products without `coi_disclosed=true` in submission
5. Reproducibility: stable scores across re-runs within declared bounds

Conformance status (`applicant` / `conformant` / `suspended`) is stored on the Scanner record and gates consensus eligibility at recomputation time.

### What partners see vs. what CSA controls

| Element | Owned by | Notes |
|---|---|---|
| Scanner brand ("powered by X") | Partner | Displayed on every submission row |
| Per-scanner pillar scores | Partner | Visible on detail pages; never hidden |
| Raw assessment artifacts | Partner | Partner retains; URI linked in submission |
| Consensus score | CSA (computed) | Derived from partner data; CSA cannot alter individual partner scores |
| Publication decision | CSA | Admin reviews before publish |
| Methodology version | CSA | Versioned spec; partners declare which version they ran |
| Conformance status | CSA | CSA can suspend a partner; excludes their data from consensus |

### AI Agent ratings — OpenClaw

AI Agents are rated through a separate CSA program, **OpenClaw** (`cloudsecurityalliance.github.io/openclaw-audit`). The RiskRubric portal links prominently to OpenClaw rather than hosting agent ratings directly. This avoids premature complexity at the V2 launch (Q3 2026 roadmap targets Models + MCP Servers first) while preserving the same methodology principles.

---

## 9. Data Residency

### Where data lives

| Data element | Location | Notes |
|---|---|---|
| PostgreSQL database | Docker volume `riskrubric-pgdata` on the DigitalOcean droplet | All structured data: services, scanners, submissions, consensus ratings, audit log |
| Raw assessment artifacts / evidence | **Partner-controlled systems** | CSA stores only a URI pointer (`evidence_uri` column); no artifacts are uploaded to CSA infrastructure |
| Static site files (HTML, JS, CSS) | Docker container `/app/static/` | Rebuilt from `prototypes/a-consensus-registry/` on each Docker build |
| Brand assets (logos) | `brand/` in repo; copied to `/app/static/brand/` at build time | CSA and CSAI Foundation white logos |
| Methodology schema download | `/app/methodology.schema.json` in container | Source of truth is the repo file; generated by `generate_schema.py` |
| Mock/synthetic data | `mock/*.json` in repo; copied to `/app/mock/` in container | `is_synthetic: true` on every record; never mixed with production data |
| Legacy V1 data | `/app/legacy/` in container (static HTML only) | No DB rows; kept entirely separate from V2 consensus |
| Cost logs | Not applicable (no LLM calls in this service) | |

### What CSA does NOT store

- Raw scan artifacts or evidence files (partner-retained)
- PII of organizations requesting ratings (no lead form; pure outbound routing)
- Session data or cookies from site visitors (no tracking implemented)
- Scanner commercial contracts or pricing

### Synthetic data guardrails

All pre-launch data carries `is_synthetic: true`. The `ScanSubmission` and `Service` ORM models expose this flag. The live site displays a banner ("All displayed data is synthetic") during pre-launch. The DB schema enforces the flag at the column level so synthetic and real rows can always be distinguished and filtered.

---

## 10. How the Public Interacts with the Site

### User journeys

#### CISO / procurement officer (primary audience)

1. Lands on `/` (Prototype A — Consensus Registry).
2. Sees the leaderboard immediately: grade badge, score, confidence index, divergence flag.
3. Uses the service-type filter (Models / MCP Servers) to narrow results.
4. Clicks a row to expand the detail panel: per-pillar bar chart, each scanner's individual scores, and an explicit divergence warning if present.
5. Takes action: if A or B grade → proceeds to procurement. If flagged for divergence → reads per-scanner breakdown. If C or below → routes to "Get Rated" for a newer assessment.
6. Optionally clicks through to partner pages to understand scanner methodologies.

#### Security analyst / auditor

1. Uses the leaderboard sort and filter controls (sort by divergence, filter by grade floor).
2. Wants to compare 2–4 services side by side → uses Compare tray (Prototype C feature, to be integrated into the main leaderboard as a power feature).
3. Downloads `methodology.schema.json` and the two CSA PDFs from `/methodology/downloads`.
4. Reads the interactive scoring explainer (Prototype B's `/methodology` content).

#### AI vendor seeking a rating

1. Lands on `/get-rated`.
2. Selects service type.
3. Sees the eligible partner scanners for that type and links out to each partner.
4. Engages a partner directly; returns to the leaderboard after assessment is published.

#### Partner scanner submitting results

1. Receives a per-scanner API key from CSA.
2. Sends `POST /api/submissions` with assessment results after completing a scan.
3. Submission enters `received` state.
4. CSA admin validates and publishes.
5. Consensus recomputes automatically; partner's results appear attributed on the service detail page.

#### Returning visitor / legacy user

- The `/legacy` route serves the V1 archive unchanged: 0–100 scale, Reputation pillar, Haize Labs / Noma / Harmonic as evaluators, "150+ Models Evaluated" framing.
- V1 data is not migrated into V2 consensus and is not displayed on the main leaderboard.

### What the site intentionally does NOT do

- Conduct or host assessments (routes to partners)
- Collect lead information from organizations seeking ratings
- Host raw evidence artifacts
- Show Agents on the main leaderboard (routed to OpenClaw)
- Reveal raw TRS values on leaderboard rows (shown only on the Methodology page as an educational tool)

---

## 11. Current Build State (Milestones)

| Milestone | Status | Notes |
|---|---|---|
| M0 — Repo scaffold | Done | Layout, CLAUDE.md, OPEN_QUESTIONS.md, DISCREPANCIES.md, brand tokens |
| M1 — Data contract + mock | Done | 12 synthetic services, 3 scanners, mock server, consensus and submission JSON |
| M2 — Prototype A | Done | Landing + leaderboard + detail report card; running in Docker at port 8006 |
| M3 — Prototype B | Done | Scrollytelling explainer + interactive TRS/α widget + downloads |
| M4 — Prototype C | Done | Compare tray + divergence heatmap |
| M5 — Prototype switcher + COMPARISON.md | Done | Jim's review checkpoint; recommendation: A as spine, B→/methodology, C→leaderboard power feature |
| M6 — Database tool | Done | PostgreSQL schema, consensus.py + tests, FastAPI endpoints, seed script, methodology.schema.json generator |
| M7 — Wire prototype to live API | Pending | Replace mock JSON with live DB reads |
| M8 — Governance polish + accessibility + perf | Pending | STAR Registry integration stub, /legacy check, WCAG 2.1 AA pass, virtualized table for 500+ rows |

---

## 12. Known Discrepancies and Open Items

### Discrepancies (whitepaper conflicts)

| ID | Issue | Resolution applied |
|---|---|---|
| D1 | Grade band gaps (e.g. 890–899 unassigned in Concept Paper) | Contiguous bands: A≥900, B 800–899, C 700–799, D 600–699, F≤599 |
| D2 | TRS polarity (Scoring Methodology = higher is worse; Concept Paper resilience = higher is better) | Store TRS; display `score_1000 = round(1000 × (1 − TRS))`. UI never mixes conventions. |
| D3 | Dynamic penalty scope (test-case vs. pillar level) | Consensus uses pillar summary scores. Test-case penalty is scanner's internal concern. TestCaseResult table exists for optional drill-down. |
| D4 | α parameter value for V2 | Seeded at 15 (V1 carry-over); marked provisional. Jim to confirm per-service-type values. |
| D5 | "Confidence Index" vs. "Coverage Index" naming | "Confidence Index" used throughout. Decision: keep it (OQ#3 answered). |

### Items deferred to later cycles

- **STAR Registry integration:** hooks exist (conformance_status field, submission pipeline) but the integration workflow is not built.
- **Dispute workflow:** `status=disputed` state exists; appeals process and evidence review workflow are TBD.
- **Auth0 admin federation:** currently plain admin API key; Auth0 integration with CSA SSO is planned.
- **Scanner org-affiliation graph:** COI gate checks `coi_disclosed` flag but the full org-affiliation graph (who owns whom) is not built.
- **Agents on main portal:** agents are on OpenClaw; full V2 agent coverage on riskrubric.ai is a post-launch roadmap item.
- **Saturation curve:** `confidence_norm = 1 − e^(−N/k)` is schema-ready (column exists) but not displayed. Off by default.

---

## 13. Areas for Improvement and Future Enhancements

### High priority (before public launch)

1. **Wire prototype A to the live API (M7).** The site currently renders from `mock/*.json` embedded in the JavaScript. Replace with `fetch('/api/leaderboard')` calls against the live FastAPI endpoints. The API contract is already defined and stable.

2. **Seed the database with methodology version + scanner records.** `seed_synthetic.py` loads mock data; a `seed_production.py` (or admin CLI command) should load the real methodology version record, real scanner records for the three launch partners, and issue their API keys.

3. **Complete WCAG 2.1 AA audit (M8).** Grade colors must be paired with letter + number labels (already done in prototype A). Keyboard navigation through the leaderboard table, focus management on the detail drawer, and color-contrast ratios on the TRS action band colors need a formal pass.

4. **Virtualized leaderboard table.** The current implementation renders all rows at once. For 500+ rated services the DOM will become heavy. A virtual scroll (e.g. a lightweight IntersectionObserver-based approach in vanilla JS, or a small library like `@tanstack/virtual`) should be added before launch.

5. **Confirm α values with Jim (D4).** The dynamic penalty parameter is seeded at 15 (V1 value) for all service types. V2 may require different tuning per service type, especially for MCP servers and agents where attack surfaces differ substantially.

### Medium priority (post-launch)

6. **Merge Prototype B's methodology content into `/methodology` route.** Prototype B's scrollytelling explainer and interactive TRS/α widget are standalone; they need to be served at `/methodology` on the live site. The simplest path is to add a `/methodology` route in `main.py` that serves Prototype B's `index.html` from a dedicated directory.

7. **Integrate Prototype C's compare tray into the leaderboard.** A "Compare" button in Prototype A's leaderboard that opens a drawer with the C-style side-by-side matrix. The `/api/compare` endpoint already supports this.

8. **Scanner conformance status dashboard.** CSA admins need a way to see all scanners, their submission history, and whether their conformance status has lapsed. Currently only accessible via the audit log API.

9. **Partner portal page (`/partners/{slug}`)** Currently the `/partners` section is static HTML in Prototype A. Build proper partner detail pages driven by the `/api/scanners/{slug}` endpoint showing a scanner's coverage, submission history, and "request a scan" link.

10. **Automated consensus recompute on scanner status change.** If a scanner is suspended, their submissions should be excluded from consensus. Currently the recompute is triggered only on submission state changes. A trigger on `scanners.conformance_status` change would auto-correct all affected service consensus ratings.

### Longer-term enhancements

11. **STAR Registry integration.** RiskRubric consensus ratings should be consumable by the STAR Registry as a trust signal in compliance workflows. This requires a defined API surface and data format negotiated with the STAR Registry team.

12. **Dispute workflow.** When a vendor disputes a rating, there is currently no structured process: the `disputed` status exists but the evidence review, appeal window, and resolution path are unbuilt. A lightweight dispute flow (ticket creation → evidence submission window → CSA review → resolution) would be a meaningful governance addition.

13. **Auth0 federation for admin access.** Replace the single `RR_ADMIN_API_KEY` with Auth0 SSO so that CSA staff can authenticate with their existing CSA credentials. Reduces key management risk and enables per-user audit attribution.

14. **Bring AI Agent ratings onto the main portal.** Currently routed to OpenClaw. As the agent evaluation methodology matures, the three-service-type experience (Models + MCP + Agents all on the same leaderboard, filterable) should be the end state.

15. **Methodology versioning with score migration.** When methodology version 2.1.0 ships, old submissions stay tagged `2.0.0` and are never retroactively re-graded. The site should surface version badges clearly and allow filtering the leaderboard by methodology version. Consider showing a "re-scored under 2.1.0" label if a vendor submits a new scan under the newer version.

16. **Scanner divergence alerting.** When a new submission causes any pillar's spread to exceed the 150-point high-divergence threshold, CSA staff should receive an automated alert so they can review whether the outlier reflects a genuine disagreement (valid) or a methodology non-conformance (needs follow-up).

17. **Machine-readable schema as an API-first artifact.** Currently `methodology.schema.json` is a static file generated by `generate_schema.py`. It should be generated dynamically from the `methodology_versions` table so it always reflects the current version record without a manual regeneration step.

18. **Public API documentation.** The FastAPI `/docs` (Swagger UI) and `/redoc` endpoints are enabled but not publicly linked. A "Developer API" page would open the data to researchers, compliance tools, and third-party integrations who want to consume RiskRubric ratings programmatically.

19. **Confidence Index refinement.** The saturation curve `C_norm = 1 − e^(−N/k)` is schema-ready (`confidence_norm` column, `saturation_enabled` flag, `k` parameter in `methodology_versions`). When the scanner ecosystem grows beyond 5–6 partners, enabling the saturation curve prevents the Confidence Index from being a marketing metric that grows without bound.

20. **Performance and caching.** Leaderboard queries hit PostgreSQL on every request. For a read-heavy public site, a Redis cache layer or an in-memory snapshot (refreshed on publish events) would dramatically reduce DB load and improve leaderboard load times under traffic.
