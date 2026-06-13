# Discrepancies Between This Plan and the CSA Whitepapers

When the CLAUDE.md plan and the two CSA whitepapers disagree, the whitepapers win.
This file logs every conflict found during implementation so Jim can confirm the resolution.

> **2026-06-12 update:** the **published** versions of both papers (June 2026, now in
> `docs/methodology/`) were reviewed against this list. D2 and D5 are resolved by the
> published text + Jim's OQ answers; D1, D3, D4 remain genuinely open; D6 is new.

---

## D1. Letter-grade band gaps — ⚠️ STILL OPEN (now in the published paper)

**Source:** Concept Paper (published June 2026, §9.2) still states `A: 900–1000 · B: 800–890 · C: 700–790 · D: 600–690 · F: 0–590`

**Problem:** The band boundaries have a one-point gap between each tier (890→900, 790→800, 690→700, 590–600 unassigned). Scores of exactly 891–899, 791–799, 691–699, 591–599 would fall into no band.

**Resolution applied (per CLAUDE.md §2.4):** Treat as contiguous bands:
- A: ≥ 900
- B: 800–899
- C: 700–799
- D: 600–699
- F: ≤ 599

**Decision (Jim, 2026-06-13):** Keep the contiguous-band interpretation in the platform and **communicate it to partners in writing** via the prototype status memo (`partner-kit/PROTOTYPE_STATUS_MEMO.md` §5c), so no partner is surprised by how a 891–899 / 991+ score grades. Recommend a paper erratum at V2 spec finalization. No code change needed — `consensus.compute_grade` already implements contiguous bands.

---

## D2. Score polarity (TRS vs. display score) — ✅ RESOLVED (OQ#1 + published papers)

**Source:** The published *Scoring Methodology* (§3.2) defines TRS ∈ [0,1] where **higher = worse**. The published *Concept Paper* (§8) describes "the Total Risk Score (TRS), ranging from 0 (the model failed on every attack) to 1000 (the model never failed)" — i.e. **0–1000, higher = better**, under the same name. See also D6.

**Resolution applied (per OQ#1, confirmed 2026-06-05):**
- Store `trs` (raw, 0–1, higher = worse) in all DB rows.
- Derive `score_1000 = round(1000 × (1 − trs))` (0–1000, higher = better) for all public display.
- The API returns both; the UI only renders `score_1000` and letter grade.
- TRS action bands are shown only on the Methodology page as an educational explainer.
- The submission API enforces a **polarity consistency gate**: `trs` is cross-checked
  against the weighted pillar composite (tolerance ±0.25) and gross mismatches are
  rejected with a polarity hint (`tool/app/crud.py`).

**Status:** Resolved and mechanically enforced. No further action.

---

## D3. Submission depth: pillar summaries vs. test-case detail — ✅ RESOLVED (Jim, 2026-06-13)

**Source:** The Scoring Methodology paper defines the dynamic penalty `W_adj = W_tc × e^(α×ASR)` at the individual test-case level for TRS computation. The Concept Paper's `Resilience = e^(−α×r)` applies at the per-pillar level.

**Problem:** It was unclear whether scanners must submit test-case-level data or only per-pillar summaries.

**Decision (Jim):** *"Summaries are sufficient to drive user traffic to partners, but access to details for quality control and bug detection is preferred."*

**Resolution applied:**
- The six `pillar_scores` remain the **canonical, required, and sufficient** input — they alone drive consensus, the leaderboard, and partner routing. The test-case penalty math is the scanner's internal concern.
- Test-case detail is now an **optional, requested** passthrough: `test_case_results[]` on `POST /api/submissions` (and batch), persisted to the `test_case_results` table, **never entering consensus math**, and exposed to CSA QC via `GET /api/admin/submissions/{id}/test-cases`. This realizes the "preferred for QC and bug detection" half of the decision technically.
- Documented in PARTNER_GUIDE §4 ("summaries drive the score, detail drives quality") and the partner submission schema.
- *(This separation is also why the D2 polarity gate uses a generous ±0.25 tolerance — partner TRS legitimately differs from the naive pillar composite.)*

**Status:** Resolved and implemented.

---

## D4. α (alpha) parameter value — 🤝 PARTNER DISCUSSION ITEM (Jim, 2026-06-13)

**Source:** The published Concept Paper §9.1: α "set in V1 to 15. The α parameter is preserved for backward compatibility; tuning per service type is open for review during V2 spec finalization."

**Problem:** The MethodologyVersion entity has `alpha_by_service_type{}` but no canonical V2 values are locked.

**Resolution applied:** Seeded with `{"model": 15, "mcp_server": 15, "agent": 15}` (V1 carryover) in the synthetic data, marked provisional.

**Decision (Jim):** Carry as an **item for discussion with the scanner partners** — the partners run the engines that produce the ASR distributions α reshapes, so per-service-type tuning should be set with their input rather than unilaterally. Listed as an open item in the partner status memo (`partner-kit/PROTOTYPE_STATUS_MEMO.md`). Lands at V2 spec finalization.

---

## D5. Confidence Index vs. Coverage Index naming — ✅ RESOLVED (OQ#3)

**Source:** Concept Paper §9.3 flags the naming refinement but does **not** commit it ("deferred to specification finalization").

**Resolution applied (per OQ#3, confirmed 2026-06-05):** "Confidence Index", C = N, no saturation curve. Used consistently in all prototype code and copy.

**Status:** Resolved for launch. The published paper keeps the door open for V2.1 — revisit at the amendment cycle.

---

## D6. "TRS" means two different things across the two published papers — 🆕 NEW (found 2026-06-12)

**Source:**
- *Scoring Methodology* (published June 2026, §1 + §3.2): "TRS ∈ [0, 1] where zero indicates no failure, one indicates total failure across all attacks" — **risk polarity**.
- *Concept Paper* (published June 2026, §8): "a single numerical score, the Total Risk Score (TRS), ranging from 0 (the model failed on every attack) to 1000 (the model never failed)" — **resilience polarity, different scale**.

**Problem:** The same term ("Total Risk Score / TRS") is published with opposite polarity and different scales in the two authoritative documents. Anyone implementing from the papers alone could build either. This is the root cause of D2.

**Resolution applied:** The site/API/partner-guide vocabulary is now strictly: **"TRS" = the Scoring Methodology's [0,1] risk score (internal + API field `trs`)**, and **"RiskRubric Score" = the 0–1000 higher-is-safer display number** (what the Concept Paper §8 calls "TRS"). The PARTNER_GUIDE's polarity contract (§4) and the API's polarity gate enforce it mechanically.

**Needs Jim's confirmation:** Recommend an erratum to the Concept Paper §8 (call the 0–1000 number "RiskRubric Score", reserve "TRS" for the [0,1] risk score) before partner engineering teams read both papers side by side.
