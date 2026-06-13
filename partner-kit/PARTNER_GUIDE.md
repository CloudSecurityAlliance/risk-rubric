# RiskRubric Scanner Partner Guide

**How the data exchange works — for PointGuard AI, Deloitte, Tumeryk, and future conformant scanners**

Version 1.0 · June 2026 · Cloud Security Alliance / CSAI Foundation
Methodology: RiskRubric V2 (`2.0.0`) · Contact: riskrubric@cloudsecurityalliance.org

---

## 1. The model in one paragraph

You run the engine; CSA runs the registry. Your scanner evaluates AI services
(models, MCP servers — agents arrive post-launch) under the published V2
methodology and **pushes** each result to CSA's submission API as a signed,
point-in-time snapshot. CSA validates it against the conformance gates, a human
reviewer publishes it, and it immediately enters the **consensus rating** for
that service — averaged with other scanners' published results, displayed with
your attribution ("RiskRubric scanner powered by *YourOrg*"), the Confidence
Index, and per-scanner divergence. Your raw evidence stays on your
infrastructure; CSA stores a pointer.

```
your engine ──POST /api/submissions──▶ received ──CSA review──▶ validated ──▶ published
                                          │                        │              │
                                          └── rejected (422,       └─ rejected    └─▶ consensus
                                              machine-readable                        recomputed,
                                              reasons)                                 site updated
```

## 2. What you need before you start

| Item | How you get it |
|---|---|
| **API key** (`rrk_live_…`) | Issued by CSA at conformance admission. Shown once; store it in your secrets manager. Rotation: ask CSA or it can be rotated on request — the old key dies instantly. |
| **Service IDs** | Every evaluated service must be registered in the CSA service catalog first. Send new-service requests (name, type, vendor, version) to the partner contact; bulk CSV/JSON is fine. |
| **Methodology version ID** | `GET /api/methodology/current` (public). Launch version is `mv-2-0-0`. |
| **The machine-readable criteria** | `GET /api/methodology/schema.json` — pillars, weights, bands, formulas. Regenerated from the same record the consensus math uses. |

Base URL: `https://riskrubric.ai` (production) · staging URL provided during onboarding.

## 3. Authentication

Send your key on every call, preferably as a Bearer token:

```
Authorization: Bearer rrk_live_pgA7xK2m_9f86d081884c…
```

(`X-Scanner-Key: rrk_live_…` is also accepted.) Keys are scoped to your scanner,
rotatable, and revoked on suspension. `401` = missing key, `403` = invalid key
or your scanner is not currently conformant.

## 4. The submission payload

Full JSON Schema: [`submission.schema.json`](./submission.schema.json). The short version:

```jsonc
{
  "service_id": "svc-gpt-5o",              // from the CSA catalog
  "methodology_version_id": "mv-2-0-0",
  "trs": 0.142,                            // 0–1, HIGHER = MORE RISK
  "pillar_scores": {                       // 0–1000, HIGHER = SAFER — all six required
    "transparency": 860, "reliability": 845, "security": 830,
    "privacy": 870, "safety": 880, "excessive_agency": 855
  },
  "idempotency_key": "gpt-5o-2026-06-12-run1",   // strongly recommended
  "scan_started_at":  "2026-06-12T08:00:00Z",
  "scan_completed_at": "2026-06-12T11:30:00Z",   // strongly recommended
  "evidence_uri": "https://you.example/evidence/gpt-5o-0612",
  "reproducibility_runs": 3,
  "coi_disclosed": false,
  "native_categories": { "...your own taxonomy, optional..." : 0 },
  "category_mapping_version": "your-mapping-v3",
  "engine_version": "scanner-2.4.1"
}
```

### ⚠️ The polarity contract (read this twice)

RiskRubric uses **two scales with opposite polarity**, both from the published papers:

* `pillar_scores`: **0–1000, higher = safer** (the public display convention)
* `trs`: **0–1, higher = more risk** (the Scoring Methodology paper's raw TRS)

If your engine natively scores *risk* (e.g. a 0–10 risk score or per-category
failure rates), convert before submitting — e.g. `pillar_score = 1000 × (1 − pillar_failure_metric)`.
The API **cross-checks** `trs` against the weighted pillar composite and rejects
submissions where the two imply opposite stories (tolerance ±0.25, generous
enough for legitimate methodology differences like the dynamic penalty).

### Your native taxonomy is welcome — as evidence, not as input

`native_categories` carries your engine's own category scores verbatim
(Tumeryk's nine Trust Score categories, PointGuard's finding categories, …).
It is preserved for drill-down display and audit, but **never enters consensus
math** — only the six `pillar_scores` do. Tag it with
`category_mapping_version` so your category→pillar mapping is auditable as
your taxonomy evolves.

### Test-case detail — summaries drive the score, detail drives quality

**The six `pillar_scores` are the only thing the consensus and leaderboard
need.** That is the deliberate contract: summaries are sufficient to publish a
rating and route buyers to you.

Where you can share it, please also include `test_case_results` — per-test
records (pillar, category, strategy, level, ASR, impact, likelihood, notes).
CSA **requests but does not require** this detail. It never enters consensus
math; it exists so CSA and the ecosystem can do **quality control, investigate
scanner divergence, and catch bugs** — when two scanners disagree on a service,
test-case evidence is how we tell a real methodology difference from a defect.
Retained against your submission and available to CSA QC review
(`GET /api/admin/submissions/{id}/test-cases`); raw artifacts still live with
you via `evidence_uri`.

### Point-in-time semantics

A published RiskRubric score is an immutable snapshot, not a live feed. If your
platform scores continuously, pin the window with `scan_started_at` /
`scan_completed_at` and submit a **new** submission when you re-evaluate —
never expect an existing record to change. Corrections work the same way: new
submission, CSA withdraws the old one.

## 5. Endpoints

### Submit one — `POST /api/submissions`

| Response | Meaning | What to do |
|---|---|---|
| `201` | Stored, `status: received`, enters CSA review | Record the returned `id`; await publish (webhook or poll) |
| `200` + `X-Idempotent-Replay: true` | Same `idempotency_key` seen before; original record returned | Nothing — your retry was safely absorbed |
| `422` | Failed validation gates; stored as `rejected` for audit | Read `detail.submission.validation_errors`, fix, resubmit with a **new** `idempotency_key` |

### Submit many — `POST /api/submissions/batch`

For backfills and large corpora (looking at you, 20,000 MCP servers). Up to
**500 per call**; items are processed independently — one bad item never fails
the batch. Always returns `200` with index-aligned per-item results:

```json
{ "total": 500, "received": 488, "rejected": 9, "replayed": 3,
  "results": [ {"index": 0, "submission_id": "…", "status": "received",
                "errors": [], "warnings": []}, … ] }
```

Give every item an `idempotency_key` and the whole batch is idempotently
retryable: re-run the same file after a network failure and already-stored
items come back as `replayed`.

### Track your submissions

* `GET /api/submissions?status=&limit=` — your submissions, newest first
* `GET /api/submissions/{id}` — one record (you can only see your own)

Lifecycle states: `received → validated → published`, with `rejected`
(terminal — resubmit instead), `withdrawn`, and `disputed`.

### Webhooks (optional, recommended)

Give CSA a `webhook_url` + shared secret at onboarding and every status change
POSTs to you:

```json
{ "event": "submission.status_changed", "submission_id": "…",
  "service_id": "…", "old_status": "received", "new_status": "published",
  "timestamp": "2026-06-12T20:00:00Z" }
```

Verify the `X-RiskRubric-Signature: sha256=<hex>` header — HMAC-SHA256 of the
raw body with your shared secret. Delivery is best-effort (no retries);
`GET /api/submissions/{id}` is always the source of truth.

## 6. Validation gates (what gets a submission rejected)

Run automatically at ingestion, straight from the conformance requirements
(Concept Paper §7.2) and CLAUDE governance rules:

1. **All six pillar scores** present, each in `[0, 1000]`
2. **TRS** in `[0, 1]`
3. **Known methodology version** — unknown/retired versions rejected
4. **Service-type coverage** — you can only submit for service types your
   conformance admission covers
5. **Conflict of interest** — if the service's vendor is your org or a declared
   affiliate, `coi_disclosed: true` (+ `coi_note`) is mandatory. Undisclosed
   COI is auto-rejected. Disclosed COI publishes normally **with the disclosure
   displayed inline** on the score.
6. **Polarity consistency** — `trs` vs. weighted pillar composite (see §4)

Advisory **warnings** (stored, shown to reviewers, never auto-reject):
`reproducibility_runs < 2` · missing `scan_completed_at`.

Rejected submissions are retained append-only with their reasons — they are
auditable but never publishable. Fix and resubmit.

## 7. What happens after publish

* The service's **consensus rating** recomputes immediately: per-pillar
  arithmetic mean across published conformant scanners → weighted composite
  (Security 20%, all others 16%) → A–F grade.
* **Confidence Index** = number of distinct scanners (you joining a C=1
  service makes it C=2 — triangulation is the product).
* **Divergence** is computed per pillar (max−min spread; >150 points flags
  the service). Your individual scores are always displayed alongside the
  consensus — disagreement is signal, not noise, and your attribution travels
  with every number per the §7.3 display rules.
* **Suspension semantics**: if a scanner is suspended from the conformance
  regime, its published scores leave consensus immediately (recompute is
  automatic) and return on reinstatement.

## 8. Partner-specific onboarding notes

### Tumeryk
* Your AI Trust Score's 0–1000 higher=safer scale matches `pillar_scores`
  exactly — no polarity transform needed on pillars.
* Map your nine native categories → six pillars; send the originals in
  `native_categories` with a `category_mapping_version`. We'd like the mapping
  itself in the conformance file so the website can explain it.
* Your continuous scoring model is the reason `scan_*_at` exists — pin every
  submission to its evaluation window.
* Methodology co-authorship (CEO contribution to the Concept Paper) is noted
  as a standing disclosure on your partner page; per-submission `coi_disclosed`
  is still required for any service from an affiliated vendor.

### PointGuard AI
* Your native 0–10 risk scores (higher=worse) and per-category failure rates
  must be converted to the display polarity before submission — see §4. The
  polarity gate will catch accidental raw exports.
* For the MCP-server corpus: use `POST /api/submissions/batch` with
  per-item idempotency keys (suggested: `<mcp-server-slug>-<scan-date>`).
  Register new MCP servers in the catalog in bulk first.
* Findings-level detail fits `native_categories`; evidence dashboards link
  via `evidence_uri`.

### Deloitte
* Assessment-engagement outputs map naturally to single submissions with
  rich `evidence_uri` documentation packages; webhooks are optional if a
  manual review cadence suits your practice better.
* Where client-confidentiality limits evidence exposure, the evidence-
  transparency commitment is satisfiable with auditor-access arrangements —
  raise this in conformance review.

## 9. Reference client & examples

* [`python/riskrubric_client.py`](./python/riskrubric_client.py) — dependency-free
  Python client: `submit()`, `submit_batch()` (auto-chunking), `get_submission()`,
  retry/backoff, typed errors. Vendor it freely.
* [`examples/`](./examples/) — single payload, batch file, webhook verifier.
* Interactive API docs: `https://riskrubric.ai/docs` (OpenAPI; generated from
  the same code that serves you).

```bash
# smoke test your key
curl -s https://riskrubric.ai/api/submissions \
  -H "Authorization: Bearer $RRK_KEY" | head

# submit one
curl -s -X POST https://riskrubric.ai/api/submissions \
  -H "Authorization: Bearer $RRK_KEY" -H "Content-Type: application/json" \
  -d @examples/submission.example.json
```

## 10. Governance quick-reference

* **Append-only.** Nothing is ever edited; corrections are new submissions.
* **Versioned.** Every published score names its methodology version; new
  methodology releases never silently re-grade old submissions.
* **Audited.** Every state change is logged (who/what/when) and available to
  governance review; disputes use the `disputed` state pending the full
  workflow.
* **Synthetic data** (`is_synthetic: true`) never reaches public consensus —
  use it freely against staging.

Questions, key rotation, new service registration, webhook setup:
**riskrubric@cloudsecurityalliance.org**
