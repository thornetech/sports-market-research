"""Command-line interface (lives INSIDE the package so ``python -m smresearch``
resolves from a clean clone — repository decision record ADR-002).

Subcommands:
  synth     generate the deterministic synthetic dataset
  ingest    run the ingestion pipeline (fixtures -> validated store)
  collect   run the bounded metered collector demo
  replay    run the time-aware replay + leakage demonstration
  research  run a research-pattern rerun (efficiency | screening | frozen)
  incident  run the data-integrity incident lifecycle demo
  demo      run everything end-to-end, writing reports to results/sample_output
  verify    run integrity / determinism self-checks

The CLI bootstraps ``sys.path`` so ``pipelines`` and ``fixtures`` (repo-root
packages) are importable when invoked as ``python -m smresearch``. Runtime is
Python standard library only; no network, no third-party imports.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Bootstrap: make repo-root packages (pipelines, fixtures) importable.
_PKG_DIR = Path(__file__).resolve().parent          # src/smresearch
_SRC_DIR = _PKG_DIR.parent                          # src
_REPO_ROOT = _SRC_DIR.parent                        # repo root
for _p in (str(_REPO_ROOT), str(_SRC_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SAMPLE_OUTPUT_DIR = _REPO_ROOT / "results" / "sample_output"
WORK_DIR = _REPO_ROOT / "work"


def _emit(obj, *, indent: int = 2) -> None:
    print(json.dumps(obj, indent=indent, sort_keys=True))


def _write_sample(name: str, obj) -> Path:
    SAMPLE_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = SAMPLE_OUTPUT_DIR / name
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def cmd_synth(args) -> int:
    from fixtures import generate_dataset
    data = generate_dataset()
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(data.to_json() + "\n", encoding="utf-8")
    _emit({"summary": data.summary(), "output": args.output})
    return 0


def cmd_ingest(args) -> int:
    from pipelines.ingest import run_ingest, run_ingest_with_recovery
    db = args.db or (WORK_DIR / "ingest.db")
    if args.recovery:
        out = run_ingest_with_recovery(db)
    else:
        out = run_ingest(db).as_dict()
    _emit(out)
    return 0


def cmd_collect(args) -> int:
    from pipelines.collect_demo import run_demo
    db = args.db or (WORK_DIR / "collector.db")
    out = run_demo(db)
    _emit(out)
    return 0


def cmd_replay(args) -> int:
    from pipelines.replay import run_replay
    out = run_replay().as_dict()
    _emit(out)
    return 0


def cmd_research(args) -> int:
    which = args.which
    if which == "efficiency":
        from pipelines.research.efficiency_study import run_efficiency_study, run_sensitivity_control
        out = run_efficiency_study().as_dict()
        out["sensitivity_control_comparison"] = run_sensitivity_control()
    elif which == "screening":
        from pipelines.research.screening_study import run_screening_study
        out = run_screening_study().as_dict()
    elif which == "frozen":
        from pipelines.research.frozen_protocol import run_frozen_protocol
        out = run_frozen_protocol().as_dict()
    else:
        print(f"unknown research target: {which}", file=sys.stderr)
        return 2
    _emit(out)
    return 0


def cmd_incident(args) -> int:
    from pipelines.incident_demo import run_incident_demo
    out = run_incident_demo(n_corrupt=args.corrupt).as_dict()
    _emit(out)
    return 0


def cmd_demo(args) -> int:
    """Run every demonstration end-to-end; write reports to results/sample_output."""
    from fixtures import generate_dataset
    from pipelines.ingest import run_ingest
    from pipelines.collect_demo import run_demo as run_collector
    from pipelines.replay import run_replay
    from pipelines.research.efficiency_study import run_efficiency_study, run_sensitivity_control
    from pipelines.research.screening_study import run_screening_study
    from pipelines.research.frozen_protocol import run_frozen_protocol
    from pipelines.incident_demo import run_incident_demo

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    # The committed demo output must be deterministic, so every run starts
    # from fresh state: remove prior demo databases (and their lock/WAL
    # sidecars) before ingesting/collecting.
    for stale in WORK_DIR.glob("demo_*.db*"):
        stale.unlink()
    data = generate_dataset()

    written = {}
    ingest = run_ingest(WORK_DIR / "demo_ingest.db").as_dict()
    written["ingest.json"] = _write_sample("ingest.json", ingest)

    collector = run_collector(WORK_DIR / "demo_collector.db", events=data.events)
    written["collector.json"] = _write_sample("collector.json", collector)

    replay = run_replay(data).as_dict()
    written["replay.json"] = _write_sample("replay.json", replay)

    efficiency = run_efficiency_study(data).as_dict()
    efficiency["sensitivity_control_comparison"] = run_sensitivity_control()
    written["efficiency_study.json"] = _write_sample("efficiency_study.json", efficiency)

    screening = run_screening_study().as_dict()
    written["screening_study.json"] = _write_sample("screening_study.json", screening)

    frozen = run_frozen_protocol().as_dict()
    written["frozen_protocol.json"] = _write_sample("frozen_protocol.json", frozen)

    incident = run_incident_demo().as_dict()
    written["incident_demo.json"] = _write_sample("incident_demo.json", incident)

    _emit({"demo": "complete", "fixtures_summary": data.summary(),
           "written": {k: str(v) for k, v in written.items()}})
    return 0


def cmd_verify(args) -> int:
    """Run integrity / determinism self-checks (a quick internal gate)."""
    from fixtures import generate_dataset
    from smresearch import storage, metrics

    checks = []
    # Determinism: generate twice, compare.
    d1 = generate_dataset().to_json()
    d2 = generate_dataset().to_json()
    checks.append(("fixture_determinism", d1 == d2))
    # Metrics known-answer: log loss of a coin flip == ln 2.
    import math
    ll = metrics.log_loss([0.5, 0.5], [1, 0])
    checks.append(("logloss_ln2", abs(ll - math.log(2)) < 1e-12))
    # Brier of perfect forecast == 0.
    checks.append(("brier_perfect", metrics.brier_score([1.0, 0.0], [1, 0]) == 0.0))
    # BH q-values monotonic.
    q = metrics.bh_qvalues([0.001, 0.008, 0.039, 0.205])
    order = sorted(range(4), key=lambda i: [0.001, 0.008, 0.039, 0.205][i])
    qs = [q[i] for i in order]
    checks.append(("bh_q_monotonic", all(qs[i] <= qs[i + 1] + 1e-12 for i in range(len(qs) - 1))))

    ok = all(v for _, v in checks)
    _emit({"verify": "pass" if ok else "fail",
           "checks": {name: val for name, val in checks}})
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="smresearch",
                                description="sports-market-research reference implementation")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("synth", help="generate the synthetic dataset")
    s.add_argument("--output", help="write dataset JSON to this path")
    s.set_defaults(func=cmd_synth)

    s = sub.add_parser("ingest", help="run the ingestion pipeline")
    s.add_argument("--db", help="SQLite path (default work/ingest.db)")
    s.add_argument("--recovery", action="store_true", help="demonstrate interruption recovery")
    s.set_defaults(func=cmd_ingest)

    s = sub.add_parser("collect", help="run the bounded collector demo")
    s.add_argument("--db", help="SQLite path (default work/collector.db)")
    s.set_defaults(func=cmd_collect)

    s = sub.add_parser("replay", help="run the replay + leakage demonstration")
    s.set_defaults(func=cmd_replay)

    s = sub.add_parser("research", help="run a research-pattern rerun")
    s.add_argument("which", choices=["efficiency", "screening", "frozen"])
    s.set_defaults(func=cmd_research)

    s = sub.add_parser("incident", help="run the incident lifecycle demo")
    s.add_argument("--corrupt", type=int, default=9, help="rows to corrupt")
    s.set_defaults(func=cmd_incident)

    s = sub.add_parser("demo", help="run everything end-to-end")
    s.set_defaults(func=cmd_demo)

    s = sub.add_parser("verify", help="run integrity/determinism self-checks")
    s.set_defaults(func=cmd_verify)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())