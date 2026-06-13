# RiskRubric V2 — Working Prototype: Status & What We Need From You

**To:** PointGuard AI · Deloitte · Tumeryk — RiskRubric V2 launch scanner partners
**From:** Cloud Security Alliance / CSAI Foundation — RiskRubric program
**Date:** June 13, 2026
**Re:** Where the V2 platform stands, how the data exchange works, and the open items we'd like to settle together before the July 29 launch

---

## 1. Why you're reading this

RiskRubric V2 has moved from concept paper to a **working prototype**: a running
database, a partner submission API, the consensus engine, and three candidate
front-end directions. This memo tells you what's real today, how your scanner
will exchange data with CSA, and the short list of decisions we want to make
*with* you rather than hand you. Nothing here changes the methodology in the
published papers — it operationalizes it.

The companion document, **`PARTNER_GUIDE.md`**, is the engineering how-to (auth,
payload, endpoints, examples, reference client). This memo is the program-level
picture.

## 2. What works in the prototype today

| Capability | Status |
|---|---|
| **Submission API** (`POST /api/submissions`) | ✅ Working — authenticated, validated, audited end-to-end |
| **Bulk ingestion** (`/api/submissions/batch`, ≤500/call, idempotent) | ✅ Working — built for large backfills (e.g. MCP-server corpora) |
| **Consensus engine** (per-pillar mean → weighted composite → A–F grade) | ✅ Working — recomputes on every publish/withdraw/suspension |
| **Confidence Index + divergence** | ✅ Working — `C = N`; per-pillar spread, >150-pt services flagged |
| **Conformance & COI gates** | ✅ Enforced at ingestion |
| **Status webhooks** (HMAC-signed) | ✅ Optional, available |
| **Public site** — consensus leaderboard, per-service report card, partner attribution on every score | ✅ Three prototype directions for your review |
| **Downloadable methodology** (human PDF + machine-readable JSON) | ✅ Live, version-locked |

All displayed data in the prototype is **synthetic and labeled**
(`is_synthetic: true`). No real assessment, score, or partner number appears.
Your real data flows only once you're issued a production key and we go live.

**Scope at launch:** AI Models and MCP Servers. AI Agents route to OpenClaw for
now, per the published roadmap (Q3 2026 for models + MCP first).

## 3. How the data exchange works (the 90-second version)

You run the engine; CSA runs the registry.

1. CSA issues your scanner a scoped, rotatable API key (`rrk_live_…`).
2. Your pipeline **pushes** each evaluation to `POST /api/submissions` as a
   point-in-time snapshot: six pillar scores (0–1000, higher = safer), the raw
   TRS, the methodology version, and an evidence pointer to artifacts you retain.
3. CSA validates it against the conformance gates, a reviewer publishes it, and
   it **immediately enters the consensus** for that service — averaged with
   other scanners, displayed with your attribution ("RiskRubric scanner powered
   by *YourOrg*"), the Confidence Index, and the per-scanner divergence.
4. Your raw evidence never leaves your infrastructure; CSA stores a pointer.

We built the contract so it fits how you already work: REST + API keys (no OAuth
ceremony), a push model (no scraping of your systems), a published JSON schema,
and a dependency-free reference client. **CSA publishes the contract — you don't
have to hand us one.** Full details in `PARTNER_GUIDE.md`, including
partner-specific onboarding notes for each of you.

## 4. What we need from you

1. **A technical reviewer** to read `PARTNER_GUIDE.md` and send back anything
   that doesn't fit your stack — this is the moment to shape the contract.
2. **Your service catalog** — the models/MCP servers you intend to submit, so we
   can register service IDs (bulk CSV/JSON is fine).
3. **A category → pillar mapping** for your native taxonomy (your engine's
   categories aren't the six pillars; we'd like to publish how you map them).
4. **Webhook endpoint + secret**, if you want push status callbacks.
5. **Pick your prototype preference** — we'll walk you through A/B/C.

## 5. Open items we'd like to settle together

These are deliberately *not* decided unilaterally.

### 5a. Submission depth — decided, and in your favor
**The six pillar summaries are all we require to publish a rating and route
buyers to you.** Where you can share it, we also *request* (don't require)
test-case-level detail — the API now accepts an optional `test_case_results`
array. It never affects your published score; it exists so CSA can do quality
control and bug detection, and so that when two scanners diverge on a service we
can tell a genuine methodology difference from a defect. Sharing it is how we
collectively keep the ecosystem credible. (Implemented; see PARTNER_GUIDE §4.)

### 5b. α (alpha) penalty tuning — **open for discussion**
The dynamic penalty `e^(α·ASR)` carries α = 15 from V1 across all service types.
The published methodology explicitly leaves per-service-type tuning open for V2
finalization. Because **you** run the engines that produce the ASR distributions
α reshapes, we want to set these values *with* your input — not impose them.
We'll bring proposed per-type α values to a working session; come with your data
on how the penalty behaves on your model vs. MCP scans. *(Tracked as
DISCREPANCIES D4.)*

### 5c. Grade-band edge — transparency note
One thing to flag plainly so no one is surprised. The published Concept Paper
prints the letter-grade bands with one-point gaps (e.g. `B: 800–890`,
`A: 900–1000`), which leaves scores like 891–899 unassigned. The prototype uses
the only sensible reading — **contiguous bands**:

> **A ≥ 900 · B 800–899 · C 700–799 · D 600–699 · F ≤ 599**

A score of 895 is a B, 905 is an A. We're recommending an erratum/clarification
to the paper at V2 spec finalization; in the meantime the platform behaves as
above and we wanted you to see it in writing. *(Tracked as DISCREPANCIES D1.)*

> A related editorial note, for your engineers reading both papers: the term
> "TRS" appears with **opposite polarity** across the two documents (the Scoring
> Methodology's TRS is 0–1 where higher = more risk; the Concept Paper §8 uses
> "TRS" for a 0–1000 where higher = safer). The platform's vocabulary is fixed:
> **TRS** = the 0–1 risk score (the API's `trs` field); **RiskRubric Score** =
> the 0–1000 display number. The submission API actively checks the two are
> consistent and rejects accidental polarity flips. *(DISCREPANCIES D6.)*

## 6. Timeline

| When | Milestone |
|---|---|
| **Now → early July** | Partner technical review of this guide; key issuance; service-catalog registration; α working session |
| **July** | Conformance dry-runs against staging with synthetic data; prototype direction locked |
| **July 29, 2026** | Target public launch — Models + MCP Servers, methodology v2.0.0 |
| **Q3 2026** | First published model + MCP assessments; Confidence Index + divergence live |
| **Q1 2027** | CSA STAR Registry integration; V2.1 amendment cycle opens |

## 7. Getting started / questions

- **Engineering how-to:** `PARTNER_GUIDE.md` (this kit)
- **Payload contract:** `submission.schema.json`
- **Reference client:** `python/riskrubric_client.py`
- **Methodology:** the two CSA papers in `docs/methodology/`, plus the
  machine-readable `methodology.schema.json`

Key issuance, service registration, webhook setup, the α working session, or
anything that doesn't fit your stack:
**riskrubric@cloudsecurityalliance.org**

We're grateful to be building this with you. The thing no single-vendor
scoreboard can do — independent triangulation of AI risk — only works because
three credible, independent engines are willing to publish into one consensus.
That's the product.
