# Changelog

All notable changes to this repository are documented here. The format is
based on [Keep a Changelog](https://keepachangelog.com/); this project uses
semantic-versioning intent (pre-1.0: the reference implementation is versioned
by milestone).

## [Unreleased] — SPORTS-06.2 final disclosure correction

### Changed

- External-review finding corrected at the architectural boundary:
  `tests/test_conditional_exclusion.py` no longer embeds the actual
  excluded historical counts in ANY form — adjacent-string
  concatenation (or encoding, arithmetic, reversible transformation,
  comments, fixtures or low-entropy hashes) is still a disclosure, so
  the public module now carries STRUCTURAL protection only (excluded
  record IDs / metric identifiers, prohibited dataset structures) and a
  negative control on a deliberately FICTIONAL sentinel. Actual
  excluded-value verification moved to a PRIVATE, assessment-only
  verifier outside this repository (the single place on disk where the
  excluded counts exist); it proves detection by injecting the actual
  values into isolated temporary copies and asserts tree isolation.
  Equivalent coverage is preserved: public IDs + structures here,
  private values + IDs there.

## [Unreleased] — SPORTS-06.1 final targeted publication corrections

### Changed

- Conditional stats.nba.com-lineage claims excluded from every public
  surface per owner decision D1/D2: the stat-register scale (register
  CLM-A02), the M20/M18 population and audit counts (CLM-C02/C03/C04),
  and the M16 reliability-audit sample count plus its power/calibration
  findings (CLM-C09). Datasets, generators, dashboard + explorer HTML,
  figure exports, embedded data, README, case studies, source docstrings
  and tests updated; the methodology lessons and the clearly-labeled
  synthetic demonstrations are preserved; no replacement historical
  measurements were invented. The validate() exclusion guard was
  extended to the newly excluded row identifiers, and a dedicated
  regression module (tests/test_conditional_exclusion.py) pins the
  absences across public surfaces using runtime-assembled search
  strings (no excluded value is embedded in any public fixture).
- Attribution: the nflverse credit remains (required for the retained
  NFL aggregates); the SportsDataverse / NBA.com credit lines remain for
  the retained lineage-derived qualitative verdicts, with an explicit
  exclusion-scope sentence added to the dashboard footer, explorer
  footer, README and docs/data-provenance.md.
- Dashboard mobile refinement (SPORTS-06.1): FIG 01 compact variant
  rebuilt with a readable compact scale and a layout computed from the
  actual legend wrap (no dead space); mobile hero order fixed so the
  research introduction precedes the counting-units disclaimer; the
  opening gained a "demonstrates" emphasis list (verified data
  engineering, preregistered screening, integrity recovery,
  point-in-time correctness, bounded collection); long in-chart
  captions/notes that clipped at phone widths are now carried as
  wrapped HTML notes below the chart (desktop unchanged).
- pages.yml deployment control: manual workflow_dispatch only (no push
  trigger); validate and deploy jobs restricted to refs/heads/main;
  SHA pins, least-privilege permissions, the full validation gate, the
  two-file allowlisted artifact and the concurrency protection are
  preserved. No GitHub workflow was executed.

## [Unreleased] — SPORTS-06 public-release preparation

### Added

- `.github/workflows/pages.yml`: GitHub Pages deployment PREPARED (no
  deployment performed): SHA-pinned actions (checkout v6.1.0,
  upload-pages-artifact v5.0.0, deploy-pages v5.0.1, verified against
  upstream 2026-12-16), least privilege (top-level `contents: read`;
  the deploy job adds only `pages: write` + `id-token: write`),
  validation-gated (the complete `./scripts/check` must pass before
  deployment), per-ref concurrency, and a two-file allowlisted artifact
  (generated dashboard at the site root, generated explorer under
  `/explorer/`) inspected byte-for-byte before upload. Pattern
  reference: the local-ai-infrastructure Pages deployment (read-only).

### Changed

- Public presentation policy (Pages-safe link surface): generated
  dashboard + explorer HTML now use absolute GitHub blob URLs for doc
  links and the deployed Pages URL for the explorer cross-link —
  relative `../` links break under Pages, where the dashboard is the
  site root and the explorer lives at `/explorer/`. Runtime remains
  fully offline: links are navigational, never runtime dependencies.
  Regenerated `dashboard/index.html` + `explorer/index.html`
  (byte-deterministic; fidelity gates pin).
- Regression controls adapted to the intentional link-surface change
  (runtime-dependency assertions unchanged; the permitted navigational
  surface is now pinned explicitly):
  `test_no_external_runtime_dependencies` + new
  `test_pages_safe_link_surface` (no relative parent links; blob-link
  targets exist in-repo; in-page anchors resolve);
  `test_explorer_has_no_external_network_deps` (SVG xmlns + the single
  provenance blob link; no relative parent links).
- Public-surface consistency (release review): the explorer footer now
  carries the same positioning line as the dashboard + README ("not a
  gambling product, betting service, picks platform or profit-generating
  system"), the explorer `<h1>` is title-case to match the dashboard
  heading, the README gains an "Internal code families" note explaining
  the SPORTS-0X / study-codename / CLM-* / D-* / ADR label families, and
  the gate step lists in `docs/reproduction.md` + `CONTRIBUTING.md` are
  synced to the eight steps `scripts/check` actually runs.
- Content-presence pins adapted to the Pages-safe link surface
  (`test_explorer_section_populated`,
  `test_review_remediation_content_present`): the same presence
  requirements now assert the absolute blob/Pages URL forms.

## [Unreleased] — SPORTS-03.1 / SPORTS-03.2 review remediation

### Added

- Per-figure CSV exports with a tidy schema (dataset, identifier, metric,
  value, unit, provenance, interpretation, claim-id) and browser-verified
  downloads; export JS newline-escape and list-indexing fixes.
- Dimensional-integrity audit: authoritative `METRIC_UNIT` map + negative
  controls in the dashboard invariant validator.
- Publication-rights register (35 claims) + data-rights review; NBA.com
  and nflverse attributions rendered in dashboard/explorer footers,
  README and data-provenance docs.
- Disclosure audit: generic structural codename patterns
  (`*-staging` tokens, codename directory paths) with owner-local pattern
  loader; committed fictional-equivalent regression tests; history
  filename scan.
- SPORTS-03.2 F-2 exclusion: M20/M18 measurement values (stats.nba.com
  lineage, commercial-rights posture pending owner/legal review) removed
  from all public artifacts; FIG 11/12 replaced by clearly labeled
  synthetic methodology demonstrations; study-population counts and
  qualitative verdicts retained; regression controls pin the absences.

### Changed

- Landing positioning: bounded signal language; plain-language research
  question; flagship figure ordering on mobile.
- Case study CS-2 rewritten without excluded measured values (shape of
  findings + methodology lesson only); README/methodology M18 passages
  qualitative.
- Quality-gate header comment now lists all eight steps (n1).

## [Unreleased] — SPORTS-03 interactive research dashboard

### Added

- `dashboard/generate.py` — deterministic stdlib generator for a single
  self-contained `dashboard/index.html`: chart-first research publication
  (24 provenance-badged figures, 12 sections), light/dark themes with system
  preference and persisted toggle, sidebar/mobile navigation, deep links with
  copy-link, tooltips, legend toggles, expandable figures, per-figure
  methodology disclosures and underlying numeric tables, embedded data
  explorer (search/sort/provenance filter) with CSV export, resolved-style
  SVG export and PNG rasterization. Offline `file://` operation; no external
  runtime dependencies, no tracking.
- `scripts/build_dashboard_data.py` — curated HISTORICAL_AGGREGATE figure
  register (`results/explorer-data/research-figures.csv`), claim-ID / source-document traced to
  the private evidence register; deterministic `--check` fidelity mode.
- Quality-gate steps: dashboard-data fidelity and dashboard regeneration
  fidelity; disclosure audit now scans `dashboard/*.html`; labeling audit
  requires a provenance badge on every dashboard figure.
- `tests/test_dashboard.py` — regeneration fidelity, source-to-visualization
  numerical fidelity, provenance classification, population accounting,
  CSV-export round-trip via an independent parser, chart geometry, negative
  controls on the invariant validator, and static accessibility assertions.

### Changed

- `scripts/build_explorer_data.py` — `manifest.csv` registry now includes
  `research-figures.csv`; both manifest writers emit identical sorted content.
- README navigation and quick start reference the dashboard.

## [Unreleased] — SPORTS-02 reference implementation

### Added

**Core package (`src/smresearch/`, stdlib-only)**
- `clock` — point-in-time correctness: capture-clock-only freshness, as-of
  joins, publication delays, future-data rejection, conservative safe-cutoff
  (+5 h TZ-ambiguity rule), temporal train/test separation, outcome
  admissibility (fail-closed).
- `normalize` — American/decimal odds conversion (exact), vig removal, TZ
  normalization, and a validation rejection taxonomy (`RejectClass`).
- `identity` — cross-provider event reconciliation (unique-or-reject ladder,
  collision suppression, explicit tested patches).
- `storage` — SQLite schema + migrations, single-writer lock, idempotent
  ingest with duplicate/conflict quarantine, final-only ingestion gate,
  append-only SHA-256 audit hash chain, interruption-safe transactions.
- `ledger` — credit ledger: cap-before-network, restart-immune append-only
  charges, per-attempt booking, duplicate-billing protection, crash-recovery
  ladder (over-charge, never under-count), reconciliation identity.
- `expiry` — immutable fail-closed hard expiry, code-level 30-day cap, no
  renewal path.
- `adapters/` — provider-neutral protocol + deterministic offline
  `MockProviderAdapter` (virtual clock, seeded failure injection).
- `integrity` — defect detectors (impossible score, winner flip, stale final,
  duplicate conflict, LOSO consensus-inversion side-swap, coverage shortfall),
  disjoint-source audit, exact-row repair planning with byte-identity
  verification.
- `metrics` — log loss, Brier, calibration/ECE, seeded bootstrap CIs, LOSO
  consensus, closing-line value, BH/Holm multiplicity, power analysis,
  pre-set verdict bars, negative-result tallying. All known-answer tested.
- `cli` / `__main__` — in-package CLI (`python -m smresearch`): synth, ingest,
  collect, replay, research, incident, demo, verify.

**Fixtures (`fixtures/`)**
- Deterministic seeded synthetic dataset generator (events, participants,
  multi-source observations, scheduled vs actual times, revisions, outages).
- Injectable 13-class defect catalog with an artifact manifest naming the
  detector that must catch each class.
- Committed `seeds.json`; planted-edge sensitivity option (default off).

**Pipelines (`pipelines/`)**
- `ingest` — validation, normalization, idempotent ingest, quarantine, audit,
  reconciliation, interruption-recovery demonstration.
- `collect_demo` — bounded metered collector (guard chain, ledger, expiry,
  cap-before-network, retry billing, crash recovery, completeness reporting).
- `replay` — time-aware replay with an executable leakage before/after
  demonstration.
- `incident_demo` — full data-integrity incident lifecycle on a synthetic
  store (corrupt → detect → contain → repair → verify → root cause →
  recurrence prevention).
- `research/` — efficiency, screening, and frozen-protocol pattern reruns on
  synthetic data, each with planted-signal sensitivity controls.

**Presentation**
- `scripts/build_explorer_data.py` — canonical `results/explorer-data/*.csv`
  from demo outputs + curated owner-cleared historical aggregates, with
  per-row provenance.
- `charts/generate.py` — 6 deterministic stdlib SVG charts (`--check`).
- `explorer/generate_explorer.py` — single self-contained offline research
  explorer (keyboard nav, data tables, CSV export, provenance labels).

**Quality & governance**
- `scripts/check` — one-command quality gate (tests, determinism/fidelity,
  disclosure audit, labeling audit, link check).
- `scripts/disclosure_audit.py`, `scripts/labeling_audit.py`,
  `scripts/link_check.py`.
- `.github/workflows/ci.yml` — CPU-only, pinned action SHAs, minimal
  permissions, bounded timeouts, no secrets/deployment.
- Test suite: known-answer statistics, negative controls, determinism,
  temporal leakage, ingestion, transactions, locks, ledger, expiry
  boundaries, retry behavior, integrity, chart/explorer data consistency,
  CSV-export round-trip, disclosure.
- Docs: README, methodology, architecture (+ 3 diagrams), data-provenance,
  reproduction, limitations, 6 decision records, runbooks, CONTRIBUTING,
  SECURITY, 7 case studies (CS-1..CS-7).

### Design constraints honored
- Runtime: Python standard library only; `pytest` is the sole dev dependency.
- Offline by construction; no network, credentials, services, or GPU.
- Synthetic-first; no third-party data redistributed; historical material is
  aggregate-only (owner-cleared).
- Deterministic generation; provenance labeled on every result artifact.

### Not yet done (deferred / out of scope for this phase)
- GitHub repository creation, remote, push, or publication (hard stop after
  SPORTS-02; private-first per D-5).
- CI success badge (added only after a real successful run is observed).
- `bench/` harness, user-supplied-data adapter SDK, multi-sport expansion,
  monitoring integration, containerization (SPORTS-01 10 §4 deferred list).