# Prototype Comparison — A vs B vs C

**For Jim Reavis to review.** Pick a direction or hybridize. Recommendation is at the bottom.

---

## Prototype A — Consensus Registry

**Concept:** Leaderboard-first. Reads like Morningstar-for-AI or the STAR Registry.

**What it does well:**
- Instantly legible to a procurement officer or CISO in under 30 seconds.
- The grade/score/confidence trio answers: "Is this safe enough to deploy?" without reading any explainer.
- V1 continuity — existing RR users recognize the A–F bands and 0–1000 scale.
- Natural fit for embedding into the STAR Registry compliance workflow.

**Limitations:**
- Less differentiation from single-vendor scoreboards. Without the explainer surfaced upfront, the multi-scanner value prop is implicit (visible in detail, but not the headline).
- COI and divergence are present but secondary.

**Best audience:** Procurement, compliance teams, CISOs buying AI services. "Just give me the number."

---

## Prototype B — Methodology Explainer

**Concept:** Education-first scrollytelling. Wins trust before showing any number.

**What it does well:**
- The interactive TRS/α widget is a competitive differentiator — no other AI rater shows their math live.
- Strong for the CSA NFP stewardship narrative: "We own the methodology, not the scores."
- Great for analyst coverage, press stories, and regulatory/government stakeholders who need to understand *why* the number means what it means.
- The "download the criteria" section is prominent — reinforces open standards positioning.

**Limitations:**
- Leaderboard is secondary. A buyer with 30 seconds won't find their answer here without scrolling.
- Verbose for repeat visitors who already trust the methodology.

**Best audience:** Security analysts, auditors, regulators, journalists covering AI governance, partner scanner recruiters.

---

## Prototype C — Compare & Diverge

**Concept:** Analyst workbench. Disagreement between scanners is the primary signal.

**What it does well:**
- Showcases the capability no single-vendor scoreboard can offer: *where do independent experts disagree?*
- The high-divergence case (Vega-Instruct: PointGuard says 650, Tumeryk says 380) is a compelling press demo.
- The consensus-vs-single-scanner toggle makes the aggregation value tangible — you can see how much the consensus moved the number.
- Filters (min confidence, divergence-only) let analysts zero in on uncertain ratings.

**Limitations:**
- Complexity is a barrier for first-time visitors. The empty state ("Select 2–4 services") requires prior intent.
- Not a good landing experience. The value is downstream of the leaderboard.

**Best audience:** Security analysts, red team leads, enterprise AI governance teams doing comparative due diligence.

---

## Recommendation

**A as the spine. B's explainer as `/methodology`. C's compare tray as a `/leaderboard` power feature.**

Rationale:

1. **The landing page and primary URL should be A.** A first-time CISO needs the answer in under 2 minutes (per the success criteria). A delivers that; B and C don't.

2. **B becomes `/methodology`.** The scrollytelling explainer + interactive widget + downloads belong on a dedicated methodology page that educates *after* the user has seen the leaderboard and wants to understand why. The interactive math widget is the highest-effort feature in B and the most differentiating — it earns a permanent page.

3. **C becomes a progressive disclosure feature inside `/leaderboard`.** Add a "Compare" button/tray at the top of the A leaderboard that opens the C experience. Power users find it; casual users don't need to see it. The divergence heatmap is directly addressable once you're already browsing the leaderboard.

4. **What this hybrid gains:** A CISO lands on A, gets the grade/score in 10 seconds, digs into a report card. An analyst runs the compare tray from the leaderboard. A regulator or partner reads the methodology page. All three journeys are complete without requiring each audience to share a single page layout.

---

## Feature Coverage Matrix

| Feature | A | B | C | Hybrid |
|---------|---|---|---|--------|
| First-time CISO reads grade in <30s | ✓ | △ | ✗ | ✓ |
| Interactive math explainer | ✗ | ✓ | ✗ | ✓ |
| Side-by-side scanner comparison | ✗ | ✗ | ✓ | ✓ |
| Divergence heatmap | partial | ✗ | ✓ | ✓ |
| Download methodology | ✓ | ✓ | ✗ | ✓ |
| Get-rated routing | ✓ | ✗ | ✗ | ✓ |
| STAR Registry alignment | ✓ | △ | △ | ✓ |
| Partner/scanner page | ✓ | ✗ | ✗ | ✓ |
