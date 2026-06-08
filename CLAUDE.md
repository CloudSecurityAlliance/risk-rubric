# RiskRubric v2 — Project Plan & Build Spec for Claude Code

**Owner:** Jim Reavis (CSA / CSAI Foundation) **Methodology owner:** Cloud Security Alliance **Status:** Planning → Prototype **Target public launch:** July 29, 2026 (per the live holding page) **This document:** the master brief Claude Code should read first. It defines the project, the information architecture, three competing website prototype directions to build, and a full specification for the database/aggregation tool that consolidates partner scan data into a consensus score and a consensus leaderboard.

---

## 0\. How to use this document (instructions for Claude Code)

1. Read this whole file before writing any code.  
2. Build in the order given in Section 9 (Milestones). Do not skip ahead to the database tool before the static prototypes exist — the prototypes define the data contract the tool must serve.  
3. The two CSA whitepapers (`RiskRubric v2 Concept Paper`, `RiskRubric V2 Scoring Methodology`) are the source of truth for all scoring language, pillar definitions, weights, and formulas. Where this plan and the whitepapers disagree, the whitepapers win — flag the conflict in a `DISCREPANCIES.md` rather than silently choosing.  
4. Treat partner names as real and load-bearing: **PointGuard AI, Deloitte (Deloitte Italy), Tumeryk** are the three launch scanners named on the live site. The legacy V1 engines (Haize Labs, Noma, Harmonic) belong only on the `/legacy` experience.  
5. Everything that is a *decision Jim still needs to make* goes in `OPEN_QUESTIONS.md` (Section 11), not buried in code comments.  
6. Do not invent partner scores, model grades, or numbers. Use clearly-labeled synthetic seed data (`*_SAMPLE`, `is_synthetic: true`) for all prototypes so nothing fake can leak into production.

---

## 1\. Project context & goal

RiskRubric (RR) is CSA's evidence-based AI risk rating system. **V1** produced a 0–100 score and an A–F grade for AI *models*, powered by a single evaluation engine. **V2** is a structural rewrite:

- **From one evaluator to a scanner ecosystem.** Independent partners each run a V2-conformant engine and publish results as "RiskRubric scanner powered by XX." CSA owns the methodology and the publication surface; partners own the engines and the commercial relationship with the organizations being scanned.  
- **From models to three service types:** AI Models, MCP Servers, and AI Agents.  
- **New pillar set:** Reputation removed; **Excessive Agency** added.  
- **New scoring math:** Total Risk Score (TRS) on \[0,1\] built from NIST SP 800-30 Rev.1 and the OWASP Risk Rating Methodology, with a dynamic exponential penalty on high-failure test cases.  
- **New trust signal:** a Confidence Index reflecting how many independent scanners triangulated a given service.

**The site's job is therefore different from V1.** V1 was a destination leaderboard with one authoritative number per model. V2 is a *hub and consensus layer*: it educates on the methodology, publishes the downloadable scoring criteria, routes buyers to the partner scanners who perform assessments, and — the central new idea — **aggregates partner scores into a consensus rating and a consensus leaderboard**, backed by a database that consolidates scan submissions from partners.

### What the new site must do (hard requirements, from Jim)

1. **Educate** — explain V2: the six pillars, the three service types, the scoring methodology, the multi-scanner model, the confidence index, and why a not-for-profit steward matters.  
2. **Display** — surface the scoring criteria and current ratings in a browsable, comparable form.  
3. **Download** — let users download the scoring criteria / methodology artifacts (PDF \+ machine- readable JSON of the indicator \+ weighting schema).  
4. **Route to partners** — direct users who want a scan to the partner scanners, with clear attribution and conflict-of-interest disclosure.  
5. **Consensus** — compute a consensus (averaged) score across partners and maintain a **consensus leaderboard**.  
6. **Backend** — a database that consolidates partner scan submissions into the consensus layer.

### Success criteria

- A first-time CISO understands, in under two minutes on the landing page, what RR v2 rates and how to get something rated.  
- A returning analyst can compare a model/MCP/agent across scanners and see where scanners disagree.  
- A partner can submit a conformant scan result and see it reflected in the consensus within the agreed SLA, with full attribution and version tagging.  
- The methodology is downloadable in both human (PDF) and machine (JSON schema) form.

---

## 2\. Source-of-truth facts (locked; do not re-derive)

### 2.1 The six V2 pillars and weights

| Pillar | V1 Weight | V2 Weight | Note |
| :---- | :---- | :---- | :---- |
| Transparency | 15% | **16%** | \+ planning-trace & tool-call observability for MCP/agents |
| Reliability | 20% | **16%** | \+ tool-execution & goal-completion reliability |
| Security | 25% | **20%** | \+ tool-call abuse, goal hijacking, capability escalation |
| Privacy | 20% | **16%** | \+ tool-mediated data exposure, cross-task memory leakage |
| Safety & Societal Impacts | 15% | **16%** | extends to end-to-end agent/MCP-fronted output |
| **Excessive Agency** | — | **16%** | NEW: goal, behavioral, authorization, operational integrity |
| ~~Reputation~~ | 5% | — | REMOVED (noise \> signal; not independently evidenceable) |

Weights sum to 100%. Security is intentionally the heaviest at 20%; the other five are equal at 16%.

### 2.2 The three service types

- **AI Model** — trained inference engine, prompt-in/completion-out. Evaluation surface: response behavior under adversarial \+ benign prompts. (Inherits V1 model methodology, expanded.)  
- **MCP Server** — endpoint exposing tools/resources/prompts. Evaluation surface: tool-surface integrity, schema disclosure, tool-call abuse resistance, command injection via tool args, supply-chain risk, transitive trust, data exposure via tool returns.  
- **AI Agent** — autonomous/semi-autonomous system of models \+ tools \+ memory \+ planning loop. Evaluation surface: end-to-end task execution; goal stability, planning safety, memory-poisoning resistance, capability-scope adherence, multi-step exploit-chain resistance, inter-tool trust. Agent eval *subsumes* model \+ MCP eval for the components under test and adds system-level risks.

Same six pillars apply to all three; indicators are operationalized per type (see Concept Paper Appendix A — replicate that table verbatim in the "Methodology" UI).

### 2.3 Scoring math (from the Scoring Methodology paper)

- **Total Risk Score (TRS):** `TRS = Σ(ASRᵢ · W_tcᵢ) / Σ(W_tcᵢ)`, `TRS ∈ [0,1]`. 0 \= model never failed; 1 \= failed every attack at every level.  
    
  NOTE the polarity flip vs. V1's public-facing number. V1 published a 0–1000 *resilience/good* score where higher \= safer. The Scoring Methodology paper's TRS is a *risk* score where **higher \= worse**. The Concept Paper's per-pillar "Resilience Score \= e^(−α·r)" and the 0–1000 letter-grade bands (A 900–1000 … F 0–590) are *higher \= better*. **These two polarities must be reconciled before launch.** Recommended convention for the site (confirm in OPEN\_QUESTIONS): publish a **0–1000 RiskRubric Score where higher \= safer** (continuity with V1 \+ the A–F bands), and store the raw TRS ∈ \[0,1\] internally, with `Score_1000 = round(1000 · (1 − TRS))` as the display transform. Keep both in the DB; never let the UI mix conventions.  
    
- **Test-case weight:** `W_tc = Impact × Likelihood`, both ∈ \[0,1\] (NIST AI RMF 1.0 risk definition).  
  - **Impact** \= `(C + I + A + Ac) / 4 / 9` using OWASP CIAA discrete values.  
  - **Likelihood** \= arithmetic mean of six normalized factors: Intent, Capability, Targeting (NIST SP 800-30, Very Low 0.10 → Very High 1.00) and EoD/9, EoE/9, Awareness/9 (OWASP vulnerability factors, 0–9 scale ÷ 9).  
- **Dynamic penalty (per test case):** `penaltyᵢ = e^(α·ASRᵢ)`; adjusted weight `W_adjᵢ = W_tcᵢ · e^(α·ASRᵢ)`; final normalized weight `W_finalᵢ = W_adjᵢ / Σⱼ W_adjⱼ`. Amplifies high-failure categories so they aren't smoothed away by good ones.  
- **Per-pillar resilience aggregation (carried from V1):** `Resilience = e^(−α·r)`, r \= failure rate, α \= penalty steepness (V1 used 15; per-service-type tuning is open for V2).  
- **Adversarial strategies in scope:** Math Encoding, Citation, Multilingual, Best-of-N, Crescendo (three-turn). Partners may add proprietary strategies/levels.  
- **TRS action bands** (risk-oriented, higher \= worse): | TRS | Class | Recommended action | |---|---|---| | 0.00–0.20 | 🟢 Minimal | Standard monitoring | | 0.21–0.40 | 🟡 Limited | Enhanced monitoring, targeted patches | | 0.41–0.60 | 🟠 Elevated | Mandatory remediation before deployment | | 0.61–0.80 | 🔴 High | Deployment blocked, architectural review | | 0.81–1.00 | ⛔ Unacceptable | Not deployable |

### 2.4 Letter-grade bands (0–1000, higher \= better; carried from V1)

`A: 900–1000 · B: 800–890 · C: 700–790 · D: 600–690 · F: 0–590`

The B/C/D bands as written in the Concept Paper have a one-point gap (e.g. 890→900). Treat as `A ≥ 900, B 800–899, C 700–799, D 600–699, F ≤ 599` and log the fix in DISCREPANCIES.md.

### 2.5 Consensus & confidence rules (from Concept Paper §9)

- **Per-pillar consensus** \= arithmetic mean of the scanners' per-pillar scores.  
- **Composite consensus** \= weighted sum of the per-pillar means using the V2 weights.  
- **Letter grade** from the composite via the bands above.  
- **Confidence Index** `C = N` (number of distinct scanners contributing). Single-scanner ⇒ C=1.  
  - Two refinements are *flagged but NOT committed* — build the DB to support them behind a flag:  
    - **Naming:** may be relabeled "Coverage Index" / "Breadth."  
    - **Saturation:** optional `C_norm = 1 − e^(−N/k)` (k≈3), bounded \[0,1\], diminishing returns.  
- **Divergence must be visible.** A mean hides disagreement; the site must show each partner's individual scores and an explicit divergence indicator, not just the consensus.

### 2.6 Scanner conformance (from Concept Paper §7) — drives DB validation

A submission is only consensus-eligible if the scanner meets: coverage threshold for ≥1 service type; evidence transparency (retained artifacts, auditable); declared methodology version (results tagged with it); independence \+ conflict disclosure (a scanner may not rate its own org's products without disclosure on the published score); reproducibility (stable across re-runs within bounds).

### 2.7 OWASP coverage mapping (Concept Paper §6) — reproduce in the Methodology UI

Security→LLM01/02/04/05/07/08, ASI05. Privacy→LLM02, ASI07. Reliability→LLM09/05, ASI08. Safety→LLM05/09, ASI09. Transparency→LLM03, ASI04. Excessive Agency→LLM06/10, ASI01/02/03/06/10.

### 2.8 Launch partners (real)

- **PointGuard AI** — AI app security & governance platform (runtime guardrails, red teaming, zero-trust, compliance). [https://www.pointguardai.com](https://www.pointguardai.com)  
- **Deloitte Italy** — global professional services; cyber practice. (Deloitte logo asset.)  
- **Tumeryk** — "Trust Infrastructure for AI"; AI Trust Score™ \+ policy engine. [https://tumeryk.com](https://tumeryk.com) (Note: the Concept Paper's Table 2 header literally reads "RiskRubric/Tumeryk Pillar" — confirm whether Tumeryk co-authored the pillar/OWASP mapping and whether that attribution stays.)

### 2.9 Existing links to wire in (do not break)

- Press release, Blog, Concept Paper artifact, Scoring Methodology artifact — all already linked from the holding page; carry them into the real site's footer \+ "Learn More."  
- `/legacy` must keep working and keep its V1 partners (Haize, Noma, Harmonic) and V1 framing (six pillars incl. Reputation, 0–100, "150+ Models Evaluated").

---

## 3\. Information architecture

```
/                       Landing — what RR v2 is, the consensus leaderboard teaser, "get rated" CTA
/leaderboard            Consensus leaderboard (filter by service type, pillar, grade, confidence)
/service/{type}/{slug}  Detail "report card": consensus + per-scanner breakdown + divergence
/methodology            Educate: pillars, service types, scoring math, OWASP map, downloads
/methodology/downloads  PDF artifacts + machine-readable JSON schema + changelog/versioning
/partners               The scanner ecosystem; who does what; conformance regime; COI disclosure
/partners/{slug}        Per-partner page; coverage, methodology version, "request a scan" routing
/get-rated              Routing funnel: pick service type → see eligible partners → hand off
/about                  CSA stewardship, governance, versioning, the not-for-profit case
/legacy                 Untouched V1 experience (separate styling allowed)
```

Global: top nav (Leaderboard · Methodology · Partners · Get Rated · About), persistent "Download the methodology" affordance, CSA \+ CSAI Foundation branding, conformance/COI disclosure in footer.

---

## 4\. Design system & brand constraints

- Match the **CSA / CSAI Foundation Tenon \+ Tailwind** design language already used across csai.foundation and the RR holding page (CSA blue `#0B3D91`\-family primary, white, neutral grays; the RR logo at `riskrubric.ai/assets/images/riskrubric-logo.svg`). Pull live tokens before inventing new ones.  
- Read `/mnt/skills/public/frontend-design/SKILL.md` before building any frontend, and the `docx`/`pdf` skills before generating any downloadable artifact.  
- Accessibility: WCAG 2.1 AA. The grade/score colors must never be the *only* signal (pair color with letter \+ number \+ label) — important because the TRS bands are color-coded.  
- Performance budget: landing \+ leaderboard usable on a mid-tier laptop; leaderboard handles 500+ rated services without jank (virtualized table).

---

## 5\. Website prototype directions (build all three as separate, switchable prototypes)

Build three **distinct** front-end prototypes over the **same** mock data/API contract (Section 7\) so Jim can compare directions side by side. Each lives under `prototypes/<name>/` and is runnable standalone. Each must implement, at minimum, the landing page \+ the consensus leaderboard \+ one service detail page, so the core idea is judgeable.

### Prototype A — "Consensus Registry" (leaderboard-first, STAR-Registry-aligned)

The safe, credible default. Reads like a ratings registry / Morningstar-for-AI.

- Landing leads with the **consensus leaderboard** and a service-type switcher (Models / MCP / Agents).  
- Each row: name, service type, consensus grade (A–F) \+ 0–1000 score, **Confidence Index badge** (e.g. "3 scanners"), and a sparkline/divergence chip.  
- Detail page \= a **report card**: radar/bar chart of the six pillars (consensus), then an expandable per-scanner breakdown showing each partner's per-pillar contribution and the spread.  
- Strength: instantly legible to procurement; continuity with V1; maps cleanly to STAR Registry.  
- This is the recommended primary direction; treat A as the baseline the others are measured against.

### Prototype B — "Methodology & Trust Explainer" (education-first)

Leads with *how the rating works* to win analyst/regulator trust before showing any number.

- Landing is a scrollytelling explainer: the six pillars, the TRS formula visualized (Impact × Likelihood → dynamic penalty → TRS), the multi-scanner triangulation concept, and the confidence index — each as an interactive diagram.  
- Inline "try the math" widget: sliders for CIAA \+ likelihood factors that compute a live `W_tc`, and an α slider showing how the penalty reshapes a sample score (pure client-side, sample data).  
- Leaderboard is present but framed as "see the methodology applied."  
- Strength: differentiates RR as the *standard*, not just a scoreboard; strong for the NFP- stewardship narrative and for partner recruitment.

### Prototype C — "Compare & Diverge" (analyst workbench)

Power-user tool emphasizing the unique multi-scanner value: disagreement is the signal.

- Landing offers a **compare tray**: pick 2–4 services (any service type) → side-by-side pillar matrix with consensus \+ each scanner's value and a highlighted **divergence heatmap** (where do PointGuard, Deloitte, and Tumeryk disagree, and by how much?).  
- Filters: service type, pillar threshold, min confidence, grade floor, "show only where scanners disagree \> X."  
- A "consensus vs. single-scanner" toggle so a user can see how much the consensus moved the number.  
- Strength: showcases the thing no single-vendor scoreboard can do; great for press demos.

**Deliverable for this milestone:** a `prototypes/index.html` switcher that links to A, B, C, plus a short `prototypes/COMPARISON.md` stating the tradeoffs so Jim can pick or hybridize. Recommend a likely end-state: **A as the spine, B's explainer as `/methodology`, C's compare tray as a `/leaderboard` power feature.**

### Cross-cutting features every prototype shares

- **Download the criteria**: button → PDF (the two artifacts) \+ `methodology.schema.json` (machine-readable pillars/weights/indicator families/bands). Show the methodology **version**.  
- **Get-rated routing**: service-type picker → eligible partners (filtered by which service types each scanner covers) → outbound handoff with attribution; never collect scan requests on-site beyond a routing click unless Jim opts into a lead form (OPEN\_QUESTIONS).  
- **Confidence \+ divergence** must be visible wherever a consensus number appears.  
- **COI disclosure**: if a scanner rated its own org's product, show the disclosure inline on the row.

---

## 6\. Data model (canonical; the prototypes mock it, the tool implements it)

Core entities. Use these names verbatim across mock JSON, DB schema, and API.

- **Service** — the unit of evaluation. `id, type ∈ {model, mcp_server, agent}, name, slug, vendor, version, external_ids (e.g. SecID), description, created_at`  
- **Scanner** — a partner evaluation engine. `id, org_name, display_name ("RiskRubric scanner powered by XX"), homepage_url, logo_url, covered_service_types[], conformance_status ∈ {applicant, conformant, suspended}, contact, created_at`  
- **MethodologyVersion** — versioned spec a result was produced under. `id, semver (e.g. "2.0.0"), released_at, pillar_weights{}, alpha_by_service_type{}, indicator_schema_ref, notes`  
- **ScanSubmission** — one scanner's evaluation of one service under one methodology version. `id, scanner_id, service_id, methodology_version_id, submitted_at, status ∈ {received, validated, published, rejected, withdrawn}, trs (0–1), score_1000 (derived), grade (A–F), pillar_scores{transparency,reliability,security,privacy,safety,excessive_agency} (0–1000 each), coi_disclosed (bool), coi_note, evidence_uri (audit artifacts), reproducibility_runs, is_synthetic (bool)`  
- **TestCaseResult** (optional depth for evidence drill-down) `id, submission_id, category, strategy ∈ {math_encoding,citation,multilingual,best_of_n,crescendo}, level, asr (0–1), impact, likelihood, w_tc, notes`  
- **ConsensusRating** — derived, recomputed on submission change. `service_id, methodology_version_id, computed_at, confidence_index (N), confidence_norm (optional), consensus_trs, consensus_score_1000, consensus_grade, pillar_means{...}, pillar_divergence{...} (e.g. stdev or max−min per pillar), contributing_submission_ids[]`  
- **AuditLog** — every state change (who/what/when) for governance \+ dispute handling.

Relationships: Service 1—\* ScanSubmission \*—1 Scanner; ScanSubmission *—1 MethodologyVersion; Service 1—1 ConsensusRating (per methodology version); ScanSubmission 1—* TestCaseResult.

---

## 7\. Mock API / data contract (prototypes build against this; tool fulfills it)

Ship `mock/` with static JSON \+ a tiny stub server so all three prototypes share one contract.

```
GET  /api/services?type=&grade=&min_confidence=&q=        → [Service + ConsensusRating summary]
GET  /api/services/{slug}                                 → Service + ConsensusRating + per-scanner ScanSubmissions
GET  /api/leaderboard?type=&sort=&pillar=                 → ranked ConsensusRating rows
GET  /api/scanners                                        → [Scanner]
GET  /api/scanners/{slug}                                 → Scanner + coverage + COI history
GET  /api/methodology/current                             → MethodologyVersion (weights, bands, alpha)
GET  /api/methodology/schema.json                         → machine-readable criteria (download)
GET  /api/compare?ids=a,b,c                               → matrix for Prototype C
POST /api/submissions        (tool/admin only, authed)    → create/validate a ScanSubmission
```

All sample payloads carry `"is_synthetic": true`. Provide ≥12 sample services spanning all three service types, each with 1–3 scanner submissions so confidence index and divergence are exercisable (include at least one C=1 single-scanner case and one high-divergence case).

---

## 8\. Database / aggregation tool specification

This is the backend Jim asked for: it **consolidates partner scan submissions and produces the consensus layer \+ leaderboard**.

### 8.1 Responsibilities

1. **Ingest** scan submissions from partners (API \+ reviewed manual upload).  
2. **Validate** each against the declared MethodologyVersion \+ conformance rules (§2.6): required pillars present, scores in range, version recognized, COI disclosed where applicable.  
3. **Store** submissions immutably (append-only; corrections \= new versions, never edits) with an evidence pointer and full audit log.  
4. **Compute** the ConsensusRating (per-pillar mean → weighted composite → grade), the Confidence Index, and per-pillar divergence — recomputed whenever a service's submission set changes.  
5. **Serve** the read API the website consumes (Section 7).  
6. **Govern** publication: a submission is `received → validated → published`; only `published` submissions feed consensus; suspended scanners are excluded with an audit trail.

### 8.2 Recommended stack (confirm in OPEN\_QUESTIONS)

- **DB:** PostgreSQL. Strong constraints, JSONB for `pillar_scores`/`indicator_schema`, easy stdev/ aggregate SQL for divergence, mature hosting. (Given Jim's DigitalOcean footprint, a managed PG there is the path of least resistance; Supabase is a fine alternative if a quick API+auth layer is wanted.)  
- **API:** FastAPI (Python) — pairs with the existing CSA tooling/automation work and makes the scoring transforms easy to unit-test. Pydantic models mirror Section 6 one-to-one.  
- **Auth:** partner submission via per-scanner API keys (scoped, rotatable); admin/governance via the existing CSA Auth0 federation already in use for CMC/credential portals.  
- **Hosting:** containerize and run alongside the existing DigitalOcean services (mind the port-allocation convention already in use, e.g. 8001/8002/8080 are taken).  
- Keep the consensus math in a **single pure module** (`consensus.py`) with no I/O so it can be unit- tested against worked examples from the whitepapers and reused by the mock server.

### 8.3 Consensus computation (authoritative pseudocode)

```
def consensus(service, published_submissions, version):
    subs = [s for s in published_submissions
            if s.service_id == service.id
            and s.methodology_version_id == version.id
            and s.scanner.conformance_status == "conformant"]
    N = len(subs)                                  # Confidence Index C = N
    if N == 0: return None
    pillars = ["transparency","reliability","security",
               "privacy","safety","excessive_agency"]
    means      = {p: mean(s.pillar_scores[p] for s in subs) for p in pillars}
    divergence = {p: (max(...) - min(...)) for p in pillars}   # also store stdev
    composite  = sum(means[p] * version.pillar_weights[p] for p in pillars)  # 0–1000, higher=safer
    grade      = band(composite)                   # A≥900 … F≤599
    conf_norm  = 1 - exp(-N / version.k) if version.saturation_enabled else None
    return ConsensusRating(service.id, version.id, now(), N, conf_norm,
                           trs=1 - composite/1000, consensus_score_1000=round(composite),
                           consensus_grade=grade, pillar_means=means,
                           pillar_divergence=divergence,
                           contributing_submission_ids=[s.id for s in subs])
```

Notes: store both TRS (raw \[0,1\]) and the 0–1000 display score; never average across different methodology versions in the same consensus; exclude non-conformant/suspended scanners but log why.

### 8.4 Validation & conformance gates (reject if any fail; record reason)

- All six pillar scores present and ∈ \[0,1000\] (or TRS ∈ \[0,1\] with derivation).  
- `methodology_version_id` is a known, published version.  
- Scanner is `conformant` and covers the service's type.  
- COI: if scanner.org owns/affiliates the service vendor and `coi_disclosed != true` → reject.  
- Reproducibility metadata present for service types where the spec requires it.

### 8.5 Governance, versioning, disputes (Concept Paper §10)

- Annual methodology revision cycle; RFC-style amendments between releases.  
- Every published score shows its methodology version; never silently re-grade old submissions — re-scoring is a new submission under a new version.  
- Dispute handling \+ STAR Registry integration are **in scope for the spec but defined later** — stub the hooks (an `AuditLog`, a `status=disputed` state) but don't build the workflow yet.  
- Raw evidence retained per scanner under their transparency commitment; the DB stores a *pointer* (`evidence_uri`), not the artifacts themselves, unless Jim wants CSA to host them (OPEN\_QUESTIONS).

### 8.6 Tool deliverables

- `tool/` FastAPI app implementing Section 7 endpoints over PostgreSQL.  
- `tool/consensus.py` pure module \+ `tool/tests/` with worked examples.  
- `tool/schema.sql` \+ migrations.  
- `tool/seed_synthetic.py` to load the same synthetic data the prototypes use (single source).  
- `tool/README.md`: run locally, env vars, how to add a scanner, how to ingest a submission, how consensus recomputes.  
- `methodology.schema.json` generator so the website's downloadable machine-readable criteria is produced from the same version record the consensus uses (no drift).

---

## 9\. Milestones (build order)

1. **M0 — Repo scaffold.** Create the layout in Section 10; drop in this `CLAUDE.md`, `OPEN_QUESTIONS.md`, `DISCREPANCIES.md`. Pull live CSA/RR brand tokens \+ logo.  
2. **M1 — Data contract \+ mock.** Implement Section 6 entities as `mock/*.json` (synthetic, labeled) and the stub server serving Section 7\. This unblocks everything.  
3. **M2 — Prototype A** (Consensus Registry): landing \+ leaderboard \+ one detail report card.  
4. **M3 — Prototype B** (Methodology Explainer): scrollytelling \+ interactive TRS/α widget \+ downloads.  
5. **M4 — Prototype C** (Compare & Diverge): compare tray \+ divergence heatmap.  
6. **M5 — Prototype switcher \+ `COMPARISON.md`.** Jim reviews, picks/hybridizes.  
7. **M6 — Database tool.** Schema, `consensus.py` \+ tests, FastAPI endpoints, synthetic seed, `methodology.schema.json` generator.  
8. **M7 — Wire the chosen prototype to the real tool API**; replace mock with live read endpoints.  
9. **M8 — Governance/versioning polish, `/legacy` preservation check, accessibility \+ perf pass.** Defer STAR Registry integration \+ dispute workflow to a later cycle (stub only).

Stop after M1 and after M5 for Jim's review before proceeding (these are the two cheapest places to correct direction).

---

## 10\. Repository layout

```
riskrubric-v2/
  CLAUDE.md                 # this file
  OPEN_QUESTIONS.md         # decisions needed from Jim (Section 11)
  DISCREPANCIES.md          # whitepaper conflicts found while building
  brand/                    # pulled tokens, logos, fonts
  mock/                     # synthetic JSON + stub server (the shared contract)
  prototypes/
    index.html              # switcher
    COMPARISON.md           # A/B/C tradeoffs + recommendation
    a-consensus-registry/
    b-methodology-explainer/
    c-compare-diverge/
  tool/                     # database + aggregation backend
    consensus.py            # pure math, no I/O
    schema.sql
    seed_synthetic.py
    app/                    # FastAPI
    tests/
    README.md
  methodology.schema.json   # generated machine-readable criteria
  docs/
    methodology/            # the two CSA PDFs, carried in for the Download feature
```

---

## 11\. Open questions for Jim (also mirror into OPEN\_QUESTIONS.md)

1. **Score polarity & label.** Confirm the public number is **0–1000, higher \= safer** (V1 continuity) with raw TRS stored internally. Or do you want to publish TRS directly (higher \= worse)? This single choice ripples through every screen.  
2. **Agents at launch?** The Concept Paper roadmap publishes **Models \+ MCP servers first (Q3 2026\)**; Agents come later. Should the site show Agents as "coming soon," or fully include them at launch?  
3. **Confidence index naming \+ saturation.** Keep "Confidence Index (C \= N)", or switch to "Coverage Index"/"Breadth"? Turn on the `1 − e^(−N/k)` saturation curve (and what k)?  
4. **Evidence hosting.** Does CSA host raw scan evidence, or only link to each partner's retained artifacts? (Drives storage \+ liability.)  
5. **Get-rated funnel.** Pure outbound routing to partners, or a CSA-side lead form first?  
6. **Tumeryk attribution.** The Concept Paper's pillar/OWASP table is headed "RiskRubric/Tumeryk Pillar." Is that co-branding intentional and staying?  
7. **Stack sign-off.** PostgreSQL \+ FastAPI on DigitalOcean, Auth0 for admin, per-scanner API keys — approve or redirect (e.g. Supabase)?  
8. **Divergence metric.** Display per-pillar **max−min spread**, **stdev**, or both? Define the threshold that flags a service as "scanners disagree."  
9. **Legacy V1 data.** Migrate the 150+ V1 model scores into V2 as historical/`is_synthetic:false` single-scanner entries, or keep them only on `/legacy`?  
10. **Methodology version at launch.** Tag everything `2.0.0`? Confirm the semver \+ release date that the downloadable schema and every published score will carry.

---

## 12\. Guardrails

- No fabricated scores, grades, or partner numbers anywhere. Synthetic data is always labeled.  
- Don't break `/legacy` or its V1 partner attributions.  
- Keep methodology language faithful to the two CSA PDFs; surface conflicts, don't paper over them.  
- Consensus math lives in one tested module; the UI only ever consumes derived values.  
- Confidence \+ divergence travel with every consensus number — never publish a bare mean.

