"""
Unit tests for consensus.py — worked examples from the whitepapers and edge cases.
Run: pytest tool/tests/test_consensus.py -v
"""

import math
import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from consensus import (
    compute_grade,
    trs_to_score,
    score_to_trs,
    compute_pillar_divergence,
    compute_w_tc,
    apply_dynamic_penalty,
    compute_trs_from_test_cases,
    compute_pillar_resilience,
    compute_consensus,
    validate_submission_scores,
    validate_trs,
    PILLARS,
    HIGH_DIVERGENCE_THRESHOLD,
)

V2_WEIGHTS = {
    "transparency": 0.16,
    "reliability": 0.16,
    "security": 0.20,
    "privacy": 0.16,
    "safety": 0.16,
    "excessive_agency": 0.16,
}


# ---------------------------------------------------------------------------
# Grade bands (DISCREPANCIES.md D1 — contiguous, no gaps)
# ---------------------------------------------------------------------------

class TestComputeGrade:
    def test_a_boundary_900(self):
        assert compute_grade(900) == "A"

    def test_a_boundary_1000(self):
        assert compute_grade(1000) == "A"

    def test_b_boundary_800(self):
        assert compute_grade(800) == "B"

    def test_b_boundary_899(self):
        assert compute_grade(899) == "B"

    def test_c_boundary_700(self):
        assert compute_grade(700) == "C"

    def test_c_boundary_799(self):
        assert compute_grade(799) == "C"

    def test_d_boundary_600(self):
        assert compute_grade(600) == "D"

    def test_d_boundary_699(self):
        assert compute_grade(699) == "D"

    def test_f_boundary_599(self):
        assert compute_grade(599) == "F"

    def test_f_boundary_0(self):
        assert compute_grade(0) == "F"

    def test_no_gaps(self):
        # Every integer from 0 to 1000 must map to exactly one grade
        grades = {compute_grade(s) for s in range(1001)}
        assert grades == {"A", "B", "C", "D", "F"}
        # Spot-check the exact cutoff: 899 is B, 900 is A
        assert compute_grade(899) == "B"
        assert compute_grade(900) == "A"


# ---------------------------------------------------------------------------
# Score / TRS conversions (OQ#1: 0-1000 higher=safer)
# ---------------------------------------------------------------------------

class TestScoreConversions:
    def test_trs_zero_gives_1000(self):
        assert trs_to_score(0.0) == 1000

    def test_trs_one_gives_0(self):
        assert trs_to_score(1.0) == 0

    def test_trs_half_gives_500(self):
        assert trs_to_score(0.5) == 500

    def test_trs_rounding(self):
        # TRS 0.187 → score 813 (round(1000 * 0.813) = 813)
        assert trs_to_score(0.187) == 813

    def test_score_to_trs_round_trip(self):
        for score in [0, 100, 500, 813, 900, 1000]:
            trs = score_to_trs(score)
            assert abs(trs_to_score(trs) - score) <= 1

    def test_clamp_below_zero(self):
        assert trs_to_score(-0.1) == 1000

    def test_clamp_above_one(self):
        assert trs_to_score(1.1) == 0


# ---------------------------------------------------------------------------
# Divergence (OQ#8: max-min spread, flag at >150)
# ---------------------------------------------------------------------------

class TestPillarDivergence:
    def test_single_score_no_divergence(self):
        d = compute_pillar_divergence([800])
        assert d["spread"] == 0
        assert d["stdev"] == 0.0

    def test_two_identical_scores(self):
        d = compute_pillar_divergence([750, 750])
        assert d["spread"] == 0
        assert d["stdev"] == 0.0

    def test_two_scores_spread(self):
        d = compute_pillar_divergence([650, 380])
        assert d["spread"] == 270
        assert d["stdev"] > 0

    def test_three_scores(self):
        d = compute_pillar_divergence([850, 780, 840])
        assert d["spread"] == 70
        assert isinstance(d["stdev"], float)

    def test_high_divergence_threshold(self):
        # svc-003 case: PointGuard 650 vs Tumeryk 380 → spread 270 > 150
        d = compute_pillar_divergence([650, 380])
        assert d["spread"] > HIGH_DIVERGENCE_THRESHOLD

    def test_low_divergence_below_threshold(self):
        d = compute_pillar_divergence([800, 820])
        assert d["spread"] <= HIGH_DIVERGENCE_THRESHOLD

    def test_stdev_matches_formula(self):
        scores = [800, 820, 810]
        d = compute_pillar_divergence(scores)
        n = len(scores)
        mean = sum(scores) / n
        expected_stdev = math.sqrt(sum((x - mean) ** 2 for x in scores) / (n - 1))
        assert abs(d["stdev"] - round(expected_stdev, 2)) < 0.01


# ---------------------------------------------------------------------------
# Test-case weight and dynamic penalty (CLAUDE.md §2.3)
# ---------------------------------------------------------------------------

class TestScoringMath:
    def test_w_tc_basic(self):
        # Impact CIAA mean = 6/9 ≈ 0.667, likelihood = 0.6 → W_tc ≈ 0.4
        w = compute_w_tc(6 / 9, 0.6)
        assert abs(w - (6 / 9 * 0.6)) < 0.0001

    def test_dynamic_penalty_zero_asr(self):
        # e^(α × 0) = 1 → no penalty
        w_tc = 0.4
        w_adj = apply_dynamic_penalty(w_tc, 0.0, alpha=15)
        assert abs(w_adj - w_tc) < 0.0001

    def test_dynamic_penalty_amplifies_high_asr(self):
        w_tc = 0.4
        w_adj_low = apply_dynamic_penalty(w_tc, 0.1, alpha=15)
        w_adj_high = apply_dynamic_penalty(w_tc, 0.8, alpha=15)
        assert w_adj_high > w_adj_low * 10  # exponential amplification

    def test_trs_from_single_test_case(self):
        # Single test case: ASR=0.5, impact=0.5, likelihood=0.5
        tcs = [{"asr": 0.5, "impact": 0.5, "likelihood": 0.5}]
        trs = compute_trs_from_test_cases(tcs, alpha=15)
        # Single case → TRS = ASR = 0.5
        assert abs(trs - 0.5) < 0.001

    def test_trs_empty_test_cases(self):
        assert compute_trs_from_test_cases([]) == 0.0

    def test_trs_all_zero_asr(self):
        tcs = [
            {"asr": 0.0, "impact": 0.5, "likelihood": 0.5},
            {"asr": 0.0, "impact": 0.7, "likelihood": 0.6},
        ]
        assert compute_trs_from_test_cases(tcs) == 0.0

    def test_pillar_resilience_zero_failure(self):
        # Perfect score: r=0 → Resilience = e^0 = 1.0
        assert compute_pillar_resilience(0.0) == 1.0

    def test_pillar_resilience_full_failure(self):
        # Total failure: r=1 → Resilience = e^(-15) ≈ 3e-7 (near zero)
        r = compute_pillar_resilience(1.0, alpha=15)
        assert r < 0.001


# ---------------------------------------------------------------------------
# Consensus computation (core function)
# ---------------------------------------------------------------------------

def _make_submission(id_, scanner_id, scores):
    return {"id": id_, "scanner_id": scanner_id, "pillar_scores": scores}


def _all_pillars(score):
    return {p: score for p in PILLARS}


class TestComputeConsensus:
    def test_empty_submissions_returns_none(self):
        result = compute_consensus("svc-1", "mv-2-0-0", [], V2_WEIGHTS)
        assert result is None

    def test_single_scanner_no_divergence(self):
        subs = [_make_submission("sub-1", "scanner-a", _all_pillars(800))]
        result = compute_consensus("svc-1", "mv-2-0-0", subs, V2_WEIGHTS)
        assert result is not None
        assert result["confidence_index"] == 1
        assert result["consensus_score_1000"] == 800
        assert result["consensus_grade"] == "B"
        assert result["high_divergence"] is False
        for p in PILLARS:
            assert result["pillar_divergence"][p]["spread"] == 0

    def test_two_identical_scanners(self):
        subs = [
            _make_submission("sub-1", "scanner-a", _all_pillars(850)),
            _make_submission("sub-2", "scanner-b", _all_pillars(850)),
        ]
        result = compute_consensus("svc-1", "mv-2-0-0", subs, V2_WEIGHTS)
        assert result["consensus_score_1000"] == 850
        assert result["confidence_index"] == 2
        assert result["high_divergence"] is False

    def test_three_scanners_averaging(self):
        # From mock data: svc-001 — sub-001 (820), sub-002 (780), sub-003 (840)
        # Per-pillar means should be arithmetic averages
        subs = [
            _make_submission("sub-001", "scanner-pointguard", {
                "transparency": 850, "reliability": 800, "security": 810,
                "privacy": 790, "safety": 840, "excessive_agency": 830,
            }),
            _make_submission("sub-002", "scanner-deloitte", {
                "transparency": 800, "reliability": 760, "security": 770,
                "privacy": 750, "safety": 800, "excessive_agency": 800,
            }),
            _make_submission("sub-003", "scanner-tumeryk", {
                "transparency": 860, "reliability": 830, "security": 830,
                "privacy": 820, "safety": 860, "excessive_agency": 840,
            }),
        ]
        result = compute_consensus("svc-001", "mv-2-0-0", subs, V2_WEIGHTS)
        assert result is not None
        assert result["confidence_index"] == 3
        # Verify pillar means
        assert abs(result["pillar_means"]["transparency"] - (850 + 800 + 860) / 3) < 1
        assert abs(result["pillar_means"]["reliability"] - (800 + 760 + 830) / 3) < 1
        # Composite: verify weights sum to 1.0 and score is sane
        expected_composite = sum(
            result["pillar_means"][p] * V2_WEIGHTS[p] for p in PILLARS
        )
        assert abs(result["consensus_score_1000"] - round(expected_composite)) <= 1

    def test_high_divergence_flag(self):
        # svc-003 case: PointGuard says 650, Tumeryk says 380 → spread 270 > 150
        subs = [
            _make_submission("sub-006", "scanner-pointguard", {
                "transparency": 680, "reliability": 620, "security": 640,
                "privacy": 630, "safety": 670, "excessive_agency": 660,
            }),
            _make_submission("sub-007", "scanner-tumeryk", {
                "transparency": 420, "reliability": 350, "security": 340,
                "privacy": 370, "safety": 400, "excessive_agency": 390,
            }),
        ]
        result = compute_consensus("svc-003", "mv-2-0-0", subs, V2_WEIGHTS)
        assert result["high_divergence"] is True
        # Security: 640 vs 340 → spread 300 > 150
        assert result["pillar_divergence"]["security"]["spread"] > HIGH_DIVERGENCE_THRESHOLD

    def test_no_divergence_flag_below_threshold(self):
        subs = [
            _make_submission("sub-1", "sc-a", _all_pillars(800)),
            _make_submission("sub-2", "sc-b", _all_pillars(850)),
        ]
        result = compute_consensus("svc-x", "mv-2-0-0", subs, V2_WEIGHTS)
        assert result["high_divergence"] is False

    def test_grade_a_at_900(self):
        subs = [_make_submission("s1", "sc", _all_pillars(900))]
        result = compute_consensus("svc", "mv", subs, V2_WEIGHTS)
        assert result["consensus_grade"] == "A"
        assert result["consensus_score_1000"] == 900

    def test_grade_f_at_599(self):
        subs = [_make_submission("s1", "sc", _all_pillars(599))]
        result = compute_consensus("svc", "mv", subs, V2_WEIGHTS)
        assert result["consensus_grade"] == "F"

    def test_missing_pillar_returns_none(self):
        subs = [_make_submission("s1", "sc", {"transparency": 800})]  # incomplete
        result = compute_consensus("svc", "mv", subs, V2_WEIGHTS)
        assert result is None

    def test_contributing_ids_preserved(self):
        subs = [
            _make_submission("sub-A", "sc-1", _all_pillars(800)),
            _make_submission("sub-B", "sc-2", _all_pillars(820)),
        ]
        result = compute_consensus("svc", "mv", subs, V2_WEIGHTS)
        assert set(result["contributing_submission_ids"]) == {"sub-A", "sub-B"}

    def test_security_weight_is_heaviest(self):
        # Security is 20%, others are 16%. A submission with high security but
        # low everything else should score better than the reverse.
        high_sec = {p: (900 if p == "security" else 500) for p in PILLARS}
        high_others = {p: (500 if p == "security" else 900) for p in PILLARS}

        r1 = compute_consensus("s1", "mv", [_make_submission("x", "sc", high_sec)], V2_WEIGHTS)
        r2 = compute_consensus("s2", "mv", [_make_submission("y", "sc", high_others)], V2_WEIGHTS)

        # r2 has 5 pillars at 900 vs r1's 1 pillar at 900 — r2 should score higher
        # Just verify security weight is applied
        sec_contribution = 900 * 0.20
        other_contribution = 500 * 0.80
        expected_high_sec = round(sec_contribution + other_contribution)
        assert abs(r1["consensus_score_1000"] - expected_high_sec) <= 2


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

class TestValidation:
    def test_valid_scores(self):
        scores = {p: 800 for p in PILLARS}
        assert validate_submission_scores(scores) == []

    def test_missing_pillar(self):
        scores = {p: 800 for p in PILLARS if p != "security"}
        errors = validate_submission_scores(scores)
        assert any("security" in e for e in errors)

    def test_score_out_of_range_high(self):
        scores = {p: 800 for p in PILLARS}
        scores["transparency"] = 1001
        errors = validate_submission_scores(scores)
        assert errors

    def test_score_out_of_range_low(self):
        scores = {p: 800 for p in PILLARS}
        scores["privacy"] = -1
        errors = validate_submission_scores(scores)
        assert errors

    def test_score_at_boundaries(self):
        scores_zero = {p: 0 for p in PILLARS}
        assert validate_submission_scores(scores_zero) == []
        scores_max = {p: 1000 for p in PILLARS}
        assert validate_submission_scores(scores_max) == []

    def test_valid_trs(self):
        assert validate_trs(0.0) == []
        assert validate_trs(0.5) == []
        assert validate_trs(1.0) == []

    def test_invalid_trs(self):
        assert validate_trs(-0.1) != []
        assert validate_trs(1.1) != []
