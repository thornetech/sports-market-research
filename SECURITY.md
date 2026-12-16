# Security policy

## Scope and posture

This repository is an **offline reference implementation and case-study
collection**. It has:

- **No live systems.** No production services, no scheduled jobs, no network
  listeners, no daemons. The collector demo runs oneshot against an offline
  mock provider.
- **No credentials.** No API keys, tokens, or secrets are present or required.
  The disclosure audit gate fails the build on any credential-shaped string.
- **No restricted data.** All datasets are synthetic and labeled; no
  third-party data, proprietary datasets, or personal financial information is
  distributed (see [docs/data-provenance.md](docs/data-provenance.md)).
- **No network at runtime.** Tests and demos are network-free by construction
  (mocked/injected transports). The only network step is the one-time
  `pip install -r requirements-dev.txt`.

## What "security" means here

Because there is no live attack surface, the security-relevant concerns for
this repository are:

1. **No secret/PII leakage** into the public tree or git history — enforced
   by `scripts/disclosure_audit.py` (generic patterns tracked in-repo;
   owner-specific patterns in a gitignored local file). It scans tracked
   file contents, generated assets, and git-history *filenames*; it does
   NOT content-scan historical blobs, so a secret committed-then-deleted
   under an allowed filename would not be caught (a documented limitation).
2. **No dependency on private infrastructure** — the repository reproduces
   from a clean clone with no owner-local files (verified in the clean-room
   step).
3. **Supply-chain minimalism** — runtime is Python standard library only; the
   single dev dependency (`pytest`) is pinned. CI uses pinned action SHAs
   verified against authoritative upstream, minimal permissions
   (`contents: read`), and bounded timeouts.

## Reporting a concern

If you believe this repository leaks something it should not (a secret, a
private path, a restricted-data reference, or a disclosure-audit gap), please
report it through the owner's GitHub security advisory / contact channel for
the `sports-market-research` repository rather than opening a public issue.
Include:

- the file and (if relevant) the git revision,
- what the concern is,
- why it should not be public.

Do not include the sensitive value itself in the report beyond what is needed
to locate it.

## Supported versions

This is a reference repository, not a supported product. The current `main`
branch is the reference state; there are no backport or maintenance releases.