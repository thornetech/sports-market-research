"""Statistical machinery known-answer tests (metrics module).

These are the 'known-answer' tests directive §11/§12 require: every
statistic is checked against an analytically known result, not merely
'ran without exception'.
"""

from __future__ import annotations

import math

import pytest

from smresearch import metrics as m


def test_log_loss_known_answers():
    # Perfect predictions -> 0.
    assert m.log_loss([1.0, 0.0], [1, 0]) == pytest.approx(0.0, abs=1e-9)
    # Constant 0.5 predictor -> ln 2.
    assert m.log_loss([0.5, 0.5, 0.5], [1, 0, 1]) == pytest.approx(math.log(2), abs=1e-12)
    # Confidently wrong -> large.
    assert m.log_loss([0.001], [1]) > 5.0
    # Hand-computed: p=0.8,y=1 -> -ln(0.8); p=0.3,y=0 -> -ln(0.7).
    expected = (-math.log(0.8) - math.log(0.7)) / 2
    assert m.log_loss([0.8, 0.3], [1, 0]) == pytest.approx(expected, abs=1e-12)


def test_brier_known_answers():
    assert m.brier_score([1.0, 0.0], [1, 0]) == 0.0  # perfect
    assert m.brier_score([0.5, 0.5], [1, 0]) == pytest.approx(0.25)  # (0.5-1)^2 avg
    assert m.brier_score([0.9, 0.1], [1, 1]) == pytest.approx(((0.1) ** 2 + (0.9) ** 2) / 2)


def test_accuracy():
    # 0.6->1 (y=1 ok), 0.4->0 (y=0 ok), 0.3->0 (y=1 wrong) => 2/3
    assert m.accuracy([0.6, 0.4, 0.3], [1, 0, 1]) == pytest.approx(2 / 3)
    assert m.accuracy([0.6, 0.4], [1, 0], threshold=0.5) == 1.0


def test_calibration_table_and_ece():
    # Well-calibrated: each bin's mean predicted ~ its observed frequency.
    probs = [0.05, 0.10, 0.90, 0.95]
    outcomes = [0, 0, 1, 1]
    table = m.calibration_table(probs, outcomes, bins=10)
    assert all(abs(b.mean_predicted - b.observed_frequency) < 0.15 for b in table)
    # Overconfident predictor (says 0.99 but only 50% happen) -> high ECE.
    over = [0.99, 0.99, 0.99, 0.99]
    obs = [0, 0, 1, 1]
    ece = m.expected_calibration_error(over, obs, bins=10)
    assert ece > 0.3


def test_bootstrap_ci_constant_effect():
    # A constant sample -> CI collapses to that constant.
    lo, hi = m.bootstrap_mean_ci([0.5] * 100, resamples=500, seed=7)
    assert lo == pytest.approx(0.5, abs=1e-9)
    assert hi == pytest.approx(0.5, abs=1e-9)


def test_bootstrap_ci_contains_mean():
    data = [float(i) for i in range(100)]
    lo, hi = m.bootstrap_mean_ci(data, resamples=1000, seed=7)
    mean = sum(data) / len(data)
    assert lo <= mean <= hi


def test_bootstrap_deterministic():
    data = [1.0, 2.0, 3.0, 4.0, 5.0]
    a = m.bootstrap_mean_ci(data, resamples=200, seed=7)
    b = m.bootstrap_mean_ci(data, resamples=200, seed=7)
    assert a == b


def test_bootstrap_ci_rejects_bad_input():
    with pytest.raises(ValueError):
        m.bootstrap_mean_ci([], resamples=100)
    with pytest.raises(ValueError):
        m.bootstrap_mean_ci([1.0], resamples=1)


def test_bh_qvalues_and_rejects():
    p = [0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205]
    q = m.bh_qvalues(p)
    rej = m.benjamini_hochberg(p, q=0.10)
    # Hand-computed known answer (BH step-up, running minimum enforced from
    # the top rank): q_(i) = min_{k >= i} ( p_(k) * n / k ), n = 8.
    expected_q = [0.008, 0.032, 0.0672, 0.0672, 0.0672, 0.08, 0.0846, 0.205]
    assert q == pytest.approx(expected_q, abs=5e-5)
    # reject count matches the q<=0.10 count, and the absolute census: 7
    # rejects (0.205 is the only non-rejection at q <= 0.10).
    assert sum(rej) == sum(1 for x in q if x <= 0.10)
    assert sum(rej) == 7
    # q-values monotonic in p order
    order = sorted(range(len(p)), key=lambda i: p[i])
    qs = [q[i] for i in order]
    assert all(qs[i] <= qs[i + 1] + 1e-12 for i in range(len(qs) - 1))
    # all-reject case
    assert all(m.benjamini_hochberg([0.001, 0.002], q=0.10))
    # none-reject case
    assert not any(m.benjamini_hochberg([0.5, 0.6], q=0.10))


def test_holm_bonferroni():
    # sorted: 0.001, 0.008, 0.009, 0.03, 0.95; Holm stops at 0.03 > 0.05/2.
    assert m.holm_bonferroni([0.001, 0.008, 0.03, 0.009, 0.95], alpha=0.05) == \
        [True, True, False, True, False]
    assert not any(m.holm_bonferroni([0.2, 0.3], alpha=0.05))


def test_expected_false_positives():
    assert m.expected_false_positives(44, 0.05) == pytest.approx(2.2)
    assert m.prob_at_least_one_fp(44, 0.05) == pytest.approx(1 - 0.95 ** 44, abs=1e-9)
    assert m.prob_at_least_one_fp(44, 0.05) > 0.8  # ~89%


def test_consensus_probability_loso():
    home = {"s1": 2.0, "s2": 2.1, "s3": 1.95}
    away = {"s1": 2.0, "s2": 1.9, "s3": 2.05}
    h, a = m.consensus_probability(home, away)
    assert h + a == pytest.approx(1.0)
    # LOSO exclusion changes the result (self-inclusion bias removed)
    h_ex, _ = m.consensus_probability(home, away, exclude="s1")
    assert h_ex != h  # LOSO exclusion shifts the consensus (self-inclusion bias removed)


def test_closing_line_value():
    # Bet at 2.00, closes 1.90 -> beat the close: 2.00/1.90 - 1 > 0.
    assert m.closing_line_value(2.0, 1.9) == pytest.approx(2.0 / 1.9 - 1)
    assert m.closing_line_value(2.0, 1.9) > 0
    # Did not beat the close.
    assert m.closing_line_value(1.9, 2.0) < 0
    with pytest.raises(ValueError):
        m.closing_line_value(1.0, 2.0)


def test_min_sample_size_and_norm_ppf():
    assert m._norm_ppf(0.975) == pytest.approx(1.96, abs=1e-3)
    assert m._norm_ppf(0.5) == pytest.approx(0.0, abs=1e-6)
    n = m.min_sample_size(0.02, 0.5)
    assert n > 0
    # Larger effect -> smaller required n.
    assert m.min_sample_size(0.10, 0.5) < m.min_sample_size(0.02, 0.5)
    with pytest.raises(ValueError):
        m.min_sample_size(0.0, 0.5)


def test_classify_cell_pre_set_bars():
    # n < min_n -> INCONCLUSIVE
    assert m.classify_cell(10, 0.5, 0.1, 0.9, min_n=30) == "INCONCLUSIVE"
    # CI entirely above floor -> CREDIBLE+
    assert m.classify_cell(50, 0.05, 0.01, 0.09, min_n=30, economic_floor=0.0) == "CREDIBLE+"
    # CI entirely below -floor -> CREDIBLE-
    assert m.classify_cell(50, -0.05, -0.09, -0.01, min_n=30, economic_floor=0.0) == "CREDIBLE-"
    # point estimate positive but CI straddles -> WEAK+
    assert m.classify_cell(50, 0.05, -0.02, 0.12, min_n=30, economic_floor=0.0) == "WEAK+"
    assert m.classify_cell(50, -0.05, -0.12, 0.02, min_n=30, economic_floor=0.0) == "WEAK-"


def test_tally_verdicts():
    cells = [m.CellVerdict("a", 50, 0.05, 0.01, 0.09, "CREDIBLE+"),
             m.CellVerdict("b", 10, 0.0, 0.0, 0.0, "INCONCLUSIVE"),
             m.CellVerdict("c", 50, 0.05, 0.01, 0.09, "CREDIBLE+")]
    assert m.tally_verdicts(cells) == {"CREDIBLE+": 2, "INCONCLUSIVE": 1}