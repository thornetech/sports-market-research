"""Statistical machinery: scoring rules, calibration, bootstrap, consensus.

Every function here is:
- pure and deterministic (seeded where stochastic),
- tested against analytically known answers in ``tests/test_metrics.py``
  (known-answer tests, not "ran without exception" tests),
- documented with its mathematical definition so a reader can verify the
  implementation against the formula.

Conventions carried over from the original research program:
- log loss in nats (natural log), per-game when averaged;
- game-level bootstrap resampling with a fixed seed and documented resample
  count (the historical default: 2,000 resamples, seed 7);
- leave-one-source-out consensus via median of implied probabilities with
  multiplicative vig removal;
- economic floors are *distinct* from statistical significance: an effect
  must clear both to be actionable.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Iterable, Sequence

# --------------------------------------------------------------------------
# Scoring rules
# --------------------------------------------------------------------------

_EPS = 1e-15


def log_loss(probs: Sequence[float], outcomes: Sequence[int]) -> float:
    """Binary log loss (nats): mean of -[y*log(p) + (1-y)*log(1-p)].

    ``probs[i]`` is the predicted probability of outcome 1 for observation
    i; ``outcomes[i]`` is 0 or 1. Perfect predictions score 0; a constant
    0.5 predictor scores ln(2) ~ 0.6931.
    """
    if len(probs) != len(outcomes):
        raise ValueError("probs and outcomes must have equal length")
    if not probs:
        raise ValueError("empty sample")
    total = 0.0
    for p, y in zip(probs, outcomes):
        if y not in (0, 1):
            raise ValueError(f"outcome must be 0 or 1, got {y!r}")
        p = min(max(float(p), _EPS), 1.0 - _EPS)
        total += -(y * math.log(p) + (1 - y) * math.log(1.0 - p))
    return total / len(probs)


def brier_score(probs: Sequence[float], outcomes: Sequence[int]) -> float:
    """Brier score: mean of (p - y)^2. Range [0, 1]; 0 is perfect."""
    if len(probs) != len(outcomes):
        raise ValueError("probs and outcomes must have equal length")
    if not probs:
        raise ValueError("empty sample")
    total = 0.0
    for p, y in zip(probs, outcomes):
        if y not in (0, 1):
            raise ValueError(f"outcome must be 0 or 1, got {y!r}")
        total += (float(p) - y) ** 2
    return total / len(probs)


def accuracy(probs: Sequence[float], outcomes: Sequence[int], threshold: float = 0.5) -> float:
    """Threshold accuracy at the given probability threshold."""
    if not probs:
        raise ValueError("empty sample")
    hits = sum(1 for p, y in zip(probs, outcomes) if (p >= threshold) == (y == 1))
    return hits / len(probs)


# --------------------------------------------------------------------------
# Calibration
# --------------------------------------------------------------------------

@dataclass
class CalibrationBin:
    bin_index: int
    lo: float
    hi: float
    count: int
    mean_predicted: float
    observed_frequency: float


def calibration_table(probs: Sequence[float], outcomes: Sequence[int],
                      bins: int = 10) -> list[CalibrationBin]:
    """Reliability-diagram bins: mean predicted vs observed frequency.

    Bins are equal-width on [0, 1]; empty bins are omitted from the list
    (the caller decides how to render gaps). Returns bins in ascending order.
    """
    if len(probs) != len(outcomes):
        raise ValueError("probs and outcomes must have equal length")
    if bins < 1:
        raise ValueError("bins must be >= 1")
    buckets: dict[int, list[tuple[float, int]]] = {i: [] for i in range(bins)}
    for p, y in zip(probs, outcomes):
        idx = min(int(float(p) * bins), bins - 1)
        idx = max(idx, 0)
        buckets[idx].append((float(p), int(y)))
    table: list[CalibrationBin] = []
    for i in range(bins):
        rows = buckets[i]
        if not rows:
            continue
        table.append(CalibrationBin(
            bin_index=i,
            lo=i / bins,
            hi=(i + 1) / bins,
            count=len(rows),
            mean_predicted=sum(p for p, _ in rows) / len(rows),
            observed_frequency=sum(y for _, y in rows) / len(rows),
        ))
    return table


def expected_calibration_error(probs: Sequence[float], outcomes: Sequence[int],
                               bins: int = 10) -> float:
    """ECE: count-weighted mean |mean_predicted - observed_frequency|.

    A perfectly calibrated forecast has ECE ~ 0. Overconfidence shows up
    as ECE well above zero — the failure mode this metric exists to
    catch.
    """
    table = calibration_table(probs, outcomes, bins=bins)
    total = sum(b.count for b in table)
    if total == 0:
        raise ValueError("no samples to calibrate")
    return sum(b.count * abs(b.mean_predicted - b.observed_frequency) for b in table) / total


# --------------------------------------------------------------------------
# Bootstrap
# --------------------------------------------------------------------------

def bootstrap_ci(statistic, samples: Sequence, *, resamples: int = 2000,
                 seed: int = 7, confidence: float = 0.95) -> tuple[float, float]:
    """Game-level (row-level) bootstrap percentile confidence interval.

    ``statistic(rows) -> float`` is called on each resample drawn *with
    replacement* from ``samples``. Deterministic for a given (seed,
    resamples, samples) triple. Default convention mirrors the historical
    study: 2,000 resamples, seed 7.
    """
    if resamples < 2:
        raise ValueError("resamples must be >= 2")
    if not samples:
        raise ValueError("empty sample")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must be in (0, 1)")
    rng = random.Random(seed)
    n = len(samples)
    values: list[float] = []
    for _ in range(resamples):
        draw = [samples[rng.randrange(n)] for _ in range(n)]
        values.append(float(statistic(draw)))
    values.sort()
    alpha = 1.0 - confidence
    lo_idx = max(0, int(math.floor(alpha / 2 * resamples)))
    hi_idx = min(resamples - 1, int(math.ceil((1 - alpha / 2) * resamples)) - 1)
    return values[lo_idx], values[hi_idx]


def bootstrap_mean_ci(samples: Sequence[float], *, resamples: int = 2000,
                      seed: int = 7, confidence: float = 0.95) -> tuple[float, float]:
    """Convenience: bootstrap CI of the sample mean."""
    return bootstrap_ci(lambda rows: sum(rows) / len(rows), samples,
                        resamples=resamples, seed=seed, confidence=confidence)


# --------------------------------------------------------------------------
# Consensus construction (leave-one-source-out, vig-removed)
# --------------------------------------------------------------------------

def consensus_probability(home_prices: dict[str, float],
                         away_prices: dict[str, float], *,
                         exclude: str | None = None) -> tuple[float, float]:
    """LOSO median consensus: returns (home_prob, away_prob), summing to 1.

    ``home_prices``/``away_prices`` map source name -> decimal price. The
    excluded source (if any) is dropped before median computation.
    """
    if exclude is not None:
        home_prices = {k: v for k, v in home_prices.items() if k != exclude}
        away_prices = {k: v for k, v in away_prices.items() if k != exclude}
    if not home_prices or not away_prices:
        raise ValueError("no prices remain after LOSO exclusion")
    if set(home_prices) != set(away_prices):
        raise ValueError("home and away price sources must match")

    def _median(values: list[float]) -> float:
        s = sorted(values)
        n = len(s)
        mid = n // 2
        return s[mid] if n % 2 else 0.5 * (s[mid - 1] + s[mid])

    home_implied = {k: 1.0 / v for k, v in home_prices.items()}
    away_implied = {k: 1.0 / v for k, v in away_prices.items()}
    home_med = _median(list(home_implied.values()))
    away_med = _median(list(away_implied.values()))
    total = home_med + away_med
    if total <= 0:
        raise ValueError("degenerate consensus")
    return home_med / total, away_med / total


def closing_line_value(open_price: float, close_price: float) -> float:
    """CLV of a bet: relative price improvement from open to close.

    Positive means you beat the close — the open price you got was more favorable than the close
    (decimal odds: lower close = worse payout for the same side, so CLV is
    computed on *implied probability*: beating the close means your price
    implied less probability than the close did).

    Derivation on implied probability (P = 1/decimal odds, same side):
    beating the close means your open implied less probability than the
    close did (P_open < P_close — you got higher odds):

        clv = (P_close - P_open) / P_open = open/close - 1

    A bet at 2.00 that closes at 1.90 beat the close: 2.00/1.90 - 1 ~ +5.3%.
    """
    if open_price <= 1.0 or close_price <= 1.0:
        raise ValueError("decimal prices must exceed 1.0")
    return open_price / close_price - 1.0


# --------------------------------------------------------------------------
# Multiplicity, power, and decision floors
# --------------------------------------------------------------------------

def benjamini_hochberg(pvalues: Sequence[float], q: float = 0.10) -> list[bool]:
    """BH step-up procedure at FDR level q; returns per-hypothesis reject flags.

    The M19 screening program used BH q <= 0.10 across 160 preregistered
    candidates. Deterministic; ties broken by rank (stable).
    """
    n = len(pvalues)
    if n == 0:
        return []
    if not 0.0 < q <= 1.0:
        raise ValueError("q must be in (0, 1]")
    order = sorted(range(n), key=lambda i: pvalues[i])
    rejected = [False] * n
    max_rank = -1
    for rank, idx in enumerate(order, start=1):
        if pvalues[idx] <= q * rank / n:
            max_rank = rank
    if max_rank > 0:
        for idx in order[:max_rank]:
            rejected[idx] = True
    return rejected


def bh_qvalues(pvalues: Sequence[float]) -> list[float]:
    """Benjamini-Hochberg adjusted p-values (q-values), original order.

    The q-value of hypothesis i is the smallest FDR level at which the BH
    step-up procedure would reject i:

        q_(i) = min_{k >= rank(i)} ( p_(k) * n / k )

    over ascending-sorted p-values, with the running minimum enforced from
    the largest rank downward (monotonicity) and clipped to [0, 1]. Returned
    in the ORIGINAL input order. Deterministic; ties handled by stable sort.

    This is the quantity the M19 screening pattern thresholds at q <= 0.10.
    (``benjamini_hochberg`` returns reject *flags* at a fixed q; this returns
    the per-hypothesis q-values so a caller can threshold at any level.)
    """
    n = len(pvalues)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda i: pvalues[i])  # ascending, stable
    adj_sorted = [0.0] * n
    running_min = 1.0
    for rank in range(n, 0, -1):                # rank = n .. 1
        idx = order[rank - 1]
        val = pvalues[idx] * n / rank
        running_min = min(running_min, val)
        adj_sorted[rank - 1] = min(1.0, running_min)
    qvals = [0.0] * n
    for rank in range(1, n + 1):
        qvals[order[rank - 1]] = adj_sorted[rank - 1]
    return qvals


def holm_bonferroni(pvalues: Sequence[float], alpha: float = 0.05) -> list[bool]:
    """Holm-Bonferroni step-down procedure at family-wise alpha."""
    n = len(pvalues)
    if n == 0:
        return []
    if not 0.0 < alpha <= 1.0:
        raise ValueError("alpha must be in (0, 1]")
    order = sorted(range(n), key=lambda i: pvalues[i])
    rejected = [False] * n
    for rank, idx in enumerate(order):
        if pvalues[idx] <= alpha / (n - rank):
            rejected[idx] = True
        else:
            break
    return rejected


def expected_false_positives(n_tests: int, alpha: float = 0.05) -> float:
    """Under a global null, n_tests independent tests yield n*alpha FPs.

    Used by the E1-style multiplicity reconciliation: 44 tests at alpha=0.05
    expect ~2.2 false positives; P(>=1) ~ 1 - 0.95^44 ~ 89%.
    """
    return n_tests * alpha


def prob_at_least_one_fp(n_tests: int, alpha: float = 0.05) -> float:
    """P(at least one false positive) = 1 - (1 - alpha)^n under global null."""
    return 1.0 - (1.0 - alpha) ** n_tests


def min_sample_size(effect: float, baseline_rate: float, *,
                    alpha: float = 0.05, power: float = 0.80) -> int:
    """Two-proportion sample size per arm (normal approximation).

    ``effect`` is the absolute difference to detect; ``baseline_rate`` the
    control-arm rate. Used for honest power reporting: the NFL key-number
    prereg was rejected precisely because its floor required ~8,960 games —
    the rejection math is this function.
    """
    if not 0.0 < baseline_rate < 1.0:
        raise ValueError("baseline_rate must be in (0, 1)")
    if effect <= 0:
        raise ValueError("effect must be positive")
    z_alpha = _norm_ppf(1.0 - alpha / 2.0)
    z_beta = _norm_ppf(power)
    p1 = baseline_rate
    p2 = baseline_rate + effect
    if not 0.0 < p2 < 1.0:
        raise ValueError("effect pushes p2 outside (0, 1)")
    p_bar = (p1 + p2) / 2.0
    numerator = (z_alpha * math.sqrt(2 * p_bar * (1 - p_bar))
                 + z_beta * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    denominator = effect ** 2
    return max(2, math.ceil(numerator / denominator))


def _norm_ppf(p: float) -> float:
    """Inverse normal CDF (Acklam's rational approximation; |err| < 1.15e-9)."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00)
    plow = 0.02425
    if p < plow:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
               ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > 1 - plow:
        q = math.sqrt(-2 * math.log(1 - p))
        return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / \
                ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


# --------------------------------------------------------------------------
# Negative-result reporting
# --------------------------------------------------------------------------

@dataclass
class CellVerdict:
    """One bookmaker-season-style cell verdict under pre-set bars."""

    cell: str
    n: int
    effect: float
    ci_lo: float
    ci_hi: float
    verdict: str  # CREDIBLE+ | CREDIBLE- | WEAK+ | WEAK- | INCONCLUSIVE | NO_BETS

    def as_dict(self) -> dict:
        return {"cell": self.cell, "n": self.n, "effect": self.effect,
                "ci_lo": self.ci_lo, "ci_hi": self.ci_hi, "verdict": self.verdict}


def classify_cell(n: int, effect: float, ci_lo: float, ci_hi: float, *,
                  min_n: int = 30, economic_floor: float = 0.0) -> str:
    """Pre-set decision bars (the historical pattern, documented):

    - n < min_n                    -> INCONCLUSIVE (too small to call)
    - CI entirely above floor+eps  -> CREDIBLE+   (robust positive)
    - CI entirely below -floor     -> CREDIBLE-   (robust negative)
    - point estimate positive only -> WEAK+
    - point estimate negative only -> WEAK-
    - otherwise                    -> INCONCLUSIVE

    The bars are set BEFORE evaluation; the classifier never moves them.
    'No credible positive' is explicitly NOT 'proof of no inefficiency' —
    per-cell power is bounded (see min_sample_size).
    """
    if n < min_n:
        return "INCONCLUSIVE"
    eps = 1e-12
    if ci_lo > economic_floor + eps:
        return "CREDIBLE+"
    if ci_hi < -economic_floor - eps:
        return "CREDIBLE-"
    if effect > economic_floor + eps:
        return "WEAK+"
    if effect < -economic_floor - eps:
        return "WEAK-"
    return "INCONCLUSIVE"


def tally_verdicts(verdicts: Iterable[CellVerdict]) -> dict[str, int]:
    """Aggregate verdict tally — the '0 credible positives' reporting unit."""
    out: dict[str, int] = {}
    for v in verdicts:
        out[v.verdict] = out.get(v.verdict, 0) + 1
    return out