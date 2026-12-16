"""Determinism tests: byte-stable fixture generation and pipeline outputs.

Covers directive §12: deterministic generation, fixture immutability, and
(chart/explorer) regeneration fidelity once those generators exist.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from fixtures import generate_dataset, load_seeds
from pipelines.ingest import run_ingest
from pipelines.replay import run_replay
from pipelines.research.efficiency_study import run_efficiency_study
from pipelines.research.screening_study import run_screening_study
from pipelines.research.frozen_protocol import run_frozen_protocol
from pipelines.incident_demo import run_incident_demo
from pipelines.collect_demo import run_demo as run_collector


def _sha(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def test_fixture_generator_byte_stable():
    a = generate_dataset().to_json()
    b = generate_dataset().to_json()
    assert a == b
    assert hashlib.sha256(a.encode()).hexdigest() == hashlib.sha256(b.encode()).hexdigest()


def test_fixture_seeds_immutable():
    """The committed seed config is not mutated by generation."""
    before = json.dumps(load_seeds(), sort_keys=True)
    generate_dataset()
    after = json.dumps(load_seeds(), sort_keys=True)
    assert before == after


def test_ingest_deterministic(tmp_path):
    a = run_ingest(tmp_path / "a.db").as_dict()
    b = run_ingest(tmp_path / "b.db").as_dict()
    assert _sha(a) == _sha(b)


def test_replay_deterministic():
    assert _sha(run_replay().as_dict()) == _sha(run_replay().as_dict())


def test_research_deterministic():
    assert _sha(run_efficiency_study().as_dict()) == _sha(run_efficiency_study().as_dict())
    assert _sha(run_screening_study().as_dict()) == _sha(run_screening_study().as_dict())
    assert _sha(run_frozen_protocol().as_dict()) == _sha(run_frozen_protocol().as_dict())


def test_incident_deterministic():
    assert _sha(run_incident_demo().as_dict()) == _sha(run_incident_demo().as_dict())


def test_collector_deterministic(tmp_path):
    events = generate_dataset().events
    a = run_collector(tmp_path / "a.db", events=events)
    b = run_collector(tmp_path / "b.db", events=events)
    assert _sha(a) == _sha(b)


def test_demo_reports_are_pure_functions_of_seeds():
    """Two independent full runs of each report agree byte-for-byte."""
    pairs = [
        (run_replay().as_dict(), run_replay().as_dict()),
        (run_efficiency_study().as_dict(), run_efficiency_study().as_dict()),
        (run_frozen_protocol().as_dict(), run_frozen_protocol().as_dict()),
    ]
    for a, b in pairs:
        assert _sha(a) == _sha(b)