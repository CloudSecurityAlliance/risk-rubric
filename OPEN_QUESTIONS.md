# Open Questions for Jim Reavis

**STATUS: ALL ANSWERED — 2026-06-05**

---

## 1. Score polarity & label ✅

**Decision:** Public number is **0–1000, higher = safer** (V1 continuity).
Raw TRS [0,1] stored internally. `score_1000 = round(1000 × (1 − TRS))` as the display transform. A–F grade bands unchanged.

---

## 2. Agents at launch ✅

**Decision:** Do **not** show an Agents tab at launch.
Instead, add a prominent link/CTA to **RiskRubric Claw** at `https://cloudsecurityalliance.github.io/openclaw-audit/` where Agents content lives.

---

## 3. Confidence Index naming + saturation ✅

**Decision:** Keep **"Confidence Index"**, raw count `C = N`.
Display as "N scanners" throughout. No saturation curve.

---

## 4. Evidence hosting ✅

**Decision:** **Link only.** CSA stores `evidence_uri` pointer; partners retain artifacts.
No CSA-side hosting, no storage cost or liability.

---

## 5. Get-rated funnel ✅

**Decision:** **Pure outbound routing.** Pick service type → see eligible partners → click through to their site.
No CSA-side lead form or data collection.

---

## 6. Tumeryk attribution ✅

**Decision:** Credit Tumeryk as a **contributor in prose** (e.g. "pillar framework developed in collaboration with Tumeryk"), not slash co-branding in headers.
Tumeryk is also listed as a launch scanner partner.

---

## 7. Stack sign-off ✅

**Decision:** **PostgreSQL + FastAPI on DigitalOcean.** Approved.
Auth0 for admin governance; per-scanner API keys for submission ingestion. Integrates with existing Docker Compose setup.

---

## 8. Divergence metric ✅

**Decision:** **Max−min spread** as the display metric.
Flag as "high divergence" when any pillar spread exceeds **150 points** (15% of the 0–1000 scale).

---

## 9. Legacy V1 data ✅

**Decision:** **Keep on `/legacy` only.** No migration into V2.
V1 data (Haize Labs, Noma, Harmonic; 0–100 scale; Reputation pillar) stays siloed on the legacy page.

---

## 10. Methodology version at launch ✅

**Decision:** **`2.0.0`, released July 29, 2026.**
Every published score and the downloadable schema carry this version.
