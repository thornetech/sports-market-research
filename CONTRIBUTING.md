# Contributing

This is a reference implementation and case-study collection, not a product
(see [ADR-006](docs/decision-records/006-what-we-deliberately-dont-ship.md)).
Contributions that fit that scope are welcome; contributions that turn it into
a framework, a betting product, or a live-system integration are not.

## Ground rules

- **Runtime is Python standard library only.** The single dev dependency is
  `pytest` (pinned in `requirements-dev.txt`). A change that adds a runtime
  dependency needs a decision record justifying it — the default is no.
- **Offline by construction.** No network, no credentials, no services, no
  GPU. Tests use mocked/injected transports. A change that introduces a network
  call at test/demo time is out of scope.
- **Synthetic-first.** No third-party data is ever redistributed. New datasets
  come from the seeded generator in `fixtures/` and are labeled synthetic.
  Historical material appears only as owner-cleared aggregate findings.
- **Determinism.** No wall-clock reads in output paths; seed every RNG; sort
  every collection before emission. `PYTHONHASHSEED=0` is assumed. Generated
  artifacts (charts, explorer, fixtures) must stay byte-stable.
- **Provenance labeling.** Every result artifact declares SYNTHETIC or
  HISTORICAL_AGGREGATE. The labeling audit enforces this.

## Development setup

```bash
git clone <repo> && cd sports-market-research
python3 -m pip install -r requirements-dev.txt
./scripts/check        # the quality gate — run this before and after every change
```

## Before you submit

`./scripts/check` must pass. It runs:

1. the pytest suite (offline),
2. chart regeneration fidelity (`--check`),
3. explorer regeneration fidelity (`--check`),
4. dashboard-data fidelity (`--check`),
5. dashboard regeneration fidelity (`--check`),
6. the disclosure / privacy audit,
7. the synthetic-labeling audit,
8. the documentation link check.

If you change the generator, pipelines, charts, or explorer, regenerate the
committed artifacts and confirm `--check` still passes. If you add a result
file, label its provenance. If you add a doc, ensure its internal links
resolve.

## Conventions

- **Tests are known-answer, not "ran without exception."** Statistical
  machinery is tested against analytically known results; validators are
  tested with negative controls (an intentionally introduced defect must be
  caught).
- **Case studies** separate the historical aggregate result from the synthetic
  rerunnable demonstration, and disclose limitations (including the absence of
  formal multiplicity control where relevant).
- **Decision records.** Significant design choices get an ADR in
  `docs/decision-records/`.
- **Honesty over polish.** Negative results are preserved; gaps are stated; no
  marketing language, no unsupported production-readiness claims.

## Scope reminders

- No betting positioning (picks, staking, bankroll, profit claims). Legitimate
  statistical/market terminology is fine and allowlisted in the disclosure
  audit.
- No live-provider integration; the mock adapter is the only provider.
- No production system is represented as public.