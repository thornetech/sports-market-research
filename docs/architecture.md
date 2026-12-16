# Architecture

Component boundaries and data flow for the reference implementation. The
design principle: **a small stdlib-only core package, thin pipelines on top,
deterministic generators underneath, and a presentation layer that consumes
committed canonical data.** No network, no third-party runtime dependencies,
no services.

## Layer map

```
┌─────────────────────────────────────────────────────────────────┐
│ presentation   charts/generate.py · explorer/generate_explorer.py │
│                (deterministic SVG/HTML from results/explorer-data) │
├─────────────────────────────────────────────────────────────────┤
│ pipelines      ingest · collect_demo · replay · incident_demo ·   │
│                research/{efficiency,screening,frozen_protocol}    │
│                (orchestration; stdlib-only)                       │
├─────────────────────────────────────────────────────────────────┤
│ core package   src/smresearch/                                    │
│   clock        point-in-time rules (capture clock, as-of, leakage)│
│   normalize    odds/TZ normalization + validation taxonomy        │
│   identity     cross-provider reconciliation (unique-or-reject)   │
│   storage      SQLite schema, migrations, single-writer lock,     │
│                idempotent ingest, quarantine, audit hash chain    │
│   ledger       credit ledger (cap-before-network, recovery)       │
│   expiry       immutable fail-closed expiry (30-day code cap)     │
│   adapters/    provider-neutral protocol + MockProviderAdapter    │
│   integrity    defect detectors, disjoint-source audit, repair    │
│   metrics      log loss/Brier/calibration/bootstrap/consensus/    │
│                multiplicity/power/verdict bars                    │
│   errors       shared exception + rejection taxonomy              │
│   cli/__main__ in-package CLI (python -m smresearch)              │
├─────────────────────────────────────────────────────────────────┤
│ fixtures       generator.py · seeds.json · artifacts.py           │
│                (deterministic seeded synthetic data + defect cat.) │
└─────────────────────────────────────────────────────────────────┘
```

## Data flow

```
fixtures/seeds.json
        │  (seeded, deterministic)
        ▼
fixtures/generator.py ──► fixtures/artifacts.py (defect injection)
        │                        │
        ▼                        ▼
   Dataset (tables + artifact manifest, all labeled synthetic)
        │
        ├──► pipelines/ingest.py ──► storage.py ──► SQLite store
        │         (validate, normalize,        (quarantine, audit chain,
        │          idempotent, quarantine)      reconciliation, lock)
        │
        ├──► pipelines/collect_demo.py ──► ledger.py + expiry.py + adapters/
        │         (planner → guard chain →        (cap-before-network,
        │          cap-before-network → fetch →    immutable expiry, mock
        │          book → store → reconcile)       provider)
        │
        ├──► pipelines/replay.py ──► clock.py + metrics.py
        │         (naive vs point-in-time;        (as-of joins, leakage
        │          leakage before/after)           demonstration)
        │
        ├──► pipelines/research/* ──► metrics.py
        │         (efficiency / screening /        (bootstrap, BH/Holm,
        │          frozen-protocol reruns)         verdict bars)
        │
        └──► pipelines/incident_demo.py ──► integrity.py + storage.py
                  (corrupt → detect → contain →     (disjoint-source audit,
                   repair → verify → root cause)     repair, byte-identity)

   Demo outputs ──► results/sample_output/*.json
        │
        ▼
   scripts/build_explorer_data.py ──► results/explorer-data/*.csv
        │                                   (canonical, provenance-labeled)
        ▼
   charts/generate.py ──► charts/*.svg
   explorer/generate_explorer.py ──► explorer/index.html
```

## Component boundaries (why each exists)

- **`clock`** isolates point-in-time correctness so no pipeline re-implements
  freshness/leakage rules. The capture-clock-only rule lives in one place.
- **`normalize`** owns the validation taxonomy (`RejectClass`); invalid records
  are classified and quarantined, never dropped silently or guessed at.
- **`identity`** owns cross-provider reconciliation (unique-or-reject ladder);
  joins never merge non-unique matches.
- **`storage`** owns schema, migrations, the single-writer lock, idempotent
  ingest, the final-only gate, quarantine, and the audit hash chain. It is the
  only module that touches SQLite.
- **`ledger` / `expiry`** own metered-API governance. The ledger is
  append-only and restart-immune; expiry is immutable and fail-closed with a
  code-level 30-day cap and no renewal path.
- **`adapters/`** isolates provider contact behind a neutral protocol; the
  mock adapter is deterministic and offline, so the collector is fully
  exercisable without a network.
- **`integrity`** owns detection (disjoint-source audit), classification, and
  repair planning with byte-identity verification.
- **`metrics`** owns the statistical machinery, every function known-answer
  tested.
- **`fixtures/`** owns data generation; everything synthetic is seeded,
  labeled, and byte-stable.

## Determinism contract

- One seeded RNG stream per generation phase, consumed in sorted order.
- No wall-clock reads in output paths (the collector uses a virtual clock).
- `PYTHONHASHSEED=0` is pinned in the gate/demo scripts; no set/dict-order
  dependence in output.
- Chart and explorer generators support `--check` byte-compare; the fixture
  generator's byte-stability is asserted in `tests/test_determinism.py`.

## Diagrams

- [Reference architecture](diagrams/reference-architecture.svg)
- [Collector guard chain](diagrams/guard-chain.svg)
- [Budget lifecycle](diagrams/budget-lifecycle.svg)

## What is deliberately NOT here

See [ADR-006](decision-records/006-what-we-deliberately-dont-ship.md): no live
provider integration, no GPU, no web framework, no database server, no
deployment tooling, no third-party runtime dependencies. The repository is a
reference implementation and case-study collection, not a product.