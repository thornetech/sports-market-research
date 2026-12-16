# Reproduction guide

How a reviewer reproduces everything in this repository, and the determinism
contract that makes reproduction meaningful.

## Requirements

- Python **3.12+** (CI runs 3.12–3.14; developed and verified on 3.14).
- `pytest` for the test suite (the only dev dependency; runtime is standard
  library only).
- **No network, no credentials, no services, no GPU.** After the one-time
  dependency install, tests and demos run fully offline.

## Setup

```bash
git clone <repo> && cd sports-market-research
python3 -m pip install -r requirements-dev.txt   # pytest only
```

## The one-command quality gate

```bash
./scripts/check
```

Runs, in order, failing the gate on any finding:

1. **pytest suite** (offline, mocked transports, zero network).
2. **Chart regeneration fidelity** (`charts/generate.py --check`, byte-compare).
3. **Explorer regeneration fidelity** (`explorer/generate_explorer.py --check`).
4. **Dashboard-data fidelity** (`scripts/build_dashboard_data.py --check`).
5. **Dashboard regeneration fidelity** (`dashboard/generate.py --check`).
6. **Disclosure / privacy audit** (`scripts/disclosure_audit.py`).
7. **Synthetic-labeling audit** (`scripts/labeling_audit.py`).
8. **Documentation link check** (`scripts/link_check.py`).

`PYTHONHASHSEED=0` is pinned inside the gate so byte-compare steps are stable
across processes.

## The end-to-end demonstration

```bash
./scripts/demo.sh
```

Runs the full chain against fresh state: synth → verify → demo (ingest,
collect, replay, research×3, incident) → writes deterministic reports to
`results/sample_output/`. Open `explorer/index.html` from `file://` — it works
offline with no server.

## Step by step

```bash
PYTHONPATH=src python3 -m smresearch synth            # generate fixtures
PYTHONPATH=src python3 -m smresearch verify           # internal self-checks
PYTHONPATH=src python3 -m smresearch ingest --recovery # ingestion + interruption recovery
PYTHONPATH=src python3 -m smresearch collect           # bounded collector demo
PYTHONPATH=src python3 -m smresearch replay            # leakage before/after
PYTHONPATH=src python3 -m smresearch research efficiency
PYTHONPATH=src python3 -m smresearch research screening
PYTHONPATH=src python3 -m smresearch research frozen
PYTHONPATH=src python3 -m smresearch incident          # incident lifecycle
PYTHONPATH=src python3 -m smresearch demo              # everything -> results/sample_output/
```

## Reproducing the charts and explorer

```bash
python3 scripts/build_explorer_data.py    # canonical CSVs from demo outputs + curated aggregates
python3 charts/generate.py                # deterministic SVG charts
python3 explorer/generate_explorer.py     # self-contained index.html
# verify fidelity (byte-compare against committed):
python3 charts/generate.py --check
python3 explorer/generate_explorer.py --check
```

## Clean-clone reproduction

A reviewer can verify the repository stands alone:

```bash
git clone <repo> /tmp/clean-clone && cd /tmp/clean-clone
python3 -m pip install -r requirements-dev.txt
./scripts/check        # green, with no owner-local files present
./scripts/demo.sh
git diff --exit-code -- results/sample_output/  # regenerated == committed (determinism; review M4)
```

The gate's generic disclosure patterns are tracked in-repo; the owner-specific
pattern file (`.local/disclosure_patterns.json`) is gitignored and **absent in a
clean clone** — the gate still runs (generic patterns only) and still passes.

## Determinism contract

Reproduction is only meaningful if outputs are stable. This repository
guarantees:

- **Seeded generation.** One `random.Random` stream per fixture phase, consumed
  in sorted order; `seeds.json` is committed.
- **No wall-clock in outputs.** The collector uses a virtual clock; reports
  carry no timestamps that vary between runs.
- **No hash-order dependence.** `PYTHONHASHSEED=0` is pinned in the gate/demo;
  every collection is sorted before emission.
- **Byte-stable artifacts.** The fixture generator, charts, and explorer are
  asserted byte-identical across runs (`tests/test_determinism.py`,
  `--check` modes).
- **Known-answer statistics.** Bootstrap/BH/log-loss/Brier are tested against
  analytically known results, not "ran without exception."

## What is deliberately NOT reproducible publicly

The **historical empirical findings** (92-cell study, M19/M20/E1/PP1 results)
cannot be re-run by the public: the underlying datasets are licensed/paid/
scraped and not redistributable. This repository publishes:

- the **methodology** (rerunnable on synthetic data via `pipelines/research/`),
- the **aggregate findings** (owner-cleared; case studies), and
- **synthetic reruns** that exercise identical code paths.

The two registers are labeled and kept separate. See
[data-provenance.md](data-provenance.md).