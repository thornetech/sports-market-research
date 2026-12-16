"""Adapter retry-classification + rate-limiter negative-control tests (M-4).

Directive §12: safety branches need coverage, not just the happy path.
``classify_retry``'s PERMANENT / FATAL / TRANSIENT branches and the
``RateLimiter`` spacing contract are exercised here (the collector happy path
and retry billing live in ``test_pipelines.py``). These are pure-function and
injectable-clock tests — no network, no wall-clock dependency.
"""

from __future__ import annotations

import pytest

from smresearch.adapters import (
    RateLimiter,
    RetryClassification,
    classify_retry,
)


def test_classify_retry_success():
    assert classify_retry(True, 200, None) == RetryClassification.SUCCESS


def test_classify_retry_transient_branches():
    # 429 / 5xx / network-class error -> TRANSIENT (retry with backoff).
    assert classify_retry(False, 429, None) == RetryClassification.TRANSIENT
    assert classify_retry(False, 500, None) == RetryClassification.TRANSIENT
    assert classify_retry(False, 503, None) == RetryClassification.TRANSIENT
    assert classify_retry(False, None, "connection reset by peer") == RetryClassification.TRANSIENT
    assert classify_retry(False, None, "request timeout") == RetryClassification.TRANSIENT


def test_classify_retry_fatal_branches():
    # 401 / 403 / 422 or auth/ceiling strings -> FATAL (halt; owner review).
    assert classify_retry(False, 401, None) == RetryClassification.FATAL
    assert classify_retry(False, 403, None) == RetryClassification.FATAL
    assert classify_retry(False, 422, None) == RetryClassification.FATAL
    assert classify_retry(False, None, "unauthorized") == RetryClassification.FATAL
    assert classify_retry(False, None, "quota_exceeded") == RetryClassification.FATAL
    # A non-2xx error text signaling a ceiling still halts (fail-closed).
    assert classify_retry(False, 402, "credit ceiling reached") == RetryClassification.FATAL


def test_classify_retry_permanent_branches():
    # Other 4xx -> PERMANENT (cost incurred; do not retry).
    assert classify_retry(False, 400, None) == RetryClassification.PERMANENT
    assert classify_retry(False, 404, None) == RetryClassification.PERMANENT
    # No status + no recognized error -> PERMANENT (safe default).
    assert classify_retry(False, None, None) == RetryClassification.PERMANENT


def test_rate_limiter_first_request_never_waits():
    slept = []
    rl = RateLimiter(min_interval_seconds=1.2)
    rl._sleep = slept.append  # injectable clock; the field is init=False
    assert rl.wait() == 0.0
    assert slept == []


def test_rate_limiter_spaces_subsequent_requests():
    slept = []
    rl = RateLimiter(min_interval_seconds=1.2)
    rl._sleep = slept.append
    rl.wait()  # first request: no wait
    # The injected sleep does not advance the monotonic clock, so the second
    # request must wait essentially the full minimum interval.
    second = rl.wait()
    assert 0.0 < second <= 1.2
    assert len(slept) == 1
    assert slept[0] == pytest.approx(second)