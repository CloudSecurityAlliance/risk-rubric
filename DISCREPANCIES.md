# Discrepancies Between This Plan and the CSA Whitepapers

When the CLAUDE.md plan and the two CSA whitepapers disagree, the whitepapers win.
This file logs every conflict found during implementation so Jim can confirm the resolution.

---

## D1. Letter-grade band gaps

**Source:** Concept Paper states `A: 900–1000 · B: 800–890 · C: 700–790 · D: 600–690 · F: 0–590`

**Problem:** The band boundaries have a one-point gap between each tier (890→900, 790→800, 690→700, 590–600 unassigned). Scores of exactly 891–899, 791–799, 691–699, 591–599 would fall into no band.

**Resolution applied (per CLAUDE.md §2.4):** Treat as contiguous bands:
- A: ≥ 900
- B: 800–899
- C: 700–799
- D: 600–699
- F: ≤ 599

**Needs Jim's confirmation:** Yes — confirm this is the intended interpretation before the grade logic ships.

---

## D2. Score polarity (TRS vs. display score)

**Source:** The *Scoring Methodology* paper defines TRS ∈ [0,1] where **higher = worse** (more risk). The *Concept Paper* defines a `Resilience Score = e^(−α·r)` and letter-grade bands (A 900–1000) where **higher = better**.

**Problem:** These two conventions are in direct conflict. A raw TRS of 0.9 is "nearly unacceptable risk" in the Scoring Methodology paper, but maps to a 0–1000 display score of 100 (F grade) — which is correct but non-obvious without the transform. The UI must never mix the two.

**Resolution applied (per CLAUDE.md §2.3):**
- Store `trs` (raw, 0–1, higher = worse) in all DB rows.
- Derive `score_1000 = round(1000 × (1 − trs))` (0–1000, higher = better) for all public display.
- The API returns both; the UI only renders `score_1000` and letter grade.
- TRS action bands (§2.3) are shown only on the Methodology page as an educational explainer, not on leaderboard rows.

**Needs Jim's confirmation:** Yes — polarity choice is Open Question #1.

---

## D3. Dynamic penalty formula application scope

**Source:** The Scoring Methodology paper defines the dynamic penalty `W_adj = W_tc × e^(α×ASR)` at the individual test-case level for TRS computation. The Concept Paper's `Resilience = e^(−α×r)` appears to apply at the per-pillar level.

**Problem:** It is unclear whether the exponential penalty is applied at test-case granularity (fine-grained, requires full test-case data) or at pillar summary level (coarse, only requires per-pillar ASR). Partners submitting only summary-level pillar scores cannot reproduce the test-case-level calculation.

**Resolution applied:** The `ScanSubmission` entity stores per-pillar scores as the canonical atomic unit for consensus math. `TestCaseResult` rows are optional depth for evidence drill-down. The consensus formula uses pillar scores, not raw test cases. The test-case penalty is the scanner's internal concern.

**Needs Jim's confirmation:** Confirm whether CSA requires scanners to submit test-case-level data or only pillar summaries.

---

## D4. α (alpha) parameter value

**Source:** CLAUDE.md §2.3 notes "V1 used 15; per-service-type tuning is open for V2." The Scoring Methodology paper does not specify a V2 α value.

**Problem:** The MethodologyVersion entity has `alpha_by_service_type{}` but no canonical values are locked for V2.

**Resolution applied:** Seeded with `{"model": 15, "mcp_server": 15, "agent": 15}` (V1 carryover) in the synthetic data. Marked as provisional.

**Needs Jim's confirmation:** What are the V2 α values per service type?

---

## D5. Confidence Index vs. Coverage Index naming

**Source:** Concept Paper §9 introduces "Confidence Index" but the CLAUDE.md notes it "may be relabeled 'Coverage Index' / 'Breadth.'"

**Problem:** Naming is not finalized. Prototypes use "Confidence Index" throughout.

**Resolution applied:** Using "Confidence Index" in all prototype code and copy, with a TODO token `<!-- TODO: confirm CI vs Coverage Index naming (OQ#3) -->` in templates.

**Needs Jim's confirmation:** Open Question #3.
