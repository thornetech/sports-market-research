"""Research-pattern reruns on synthetic data (methodology demonstrations).

- ``efficiency_study``  CS-1 pattern: cell-level market-efficiency testing
                        with LOSO-style consensus, bootstrap CIs, pre-set
                        verdict bars, and a planted-edge sensitivity control.
- ``screening_study``   CS-3 pattern: many preregistered candidates, frozen
                        baseline, BH multiplicity, planted-leakage sensitivity,
                        full registry preservation.
- ``frozen_protocol``   CS-4 pattern: protocol SHA-256 freeze before holdout,
                        economic floors, multiplicity accounting, hash
                        re-verification after execution.

Every output is labeled ``SYNTHETIC``. These rerun the *methodology*; the
historical findings live in the case studies (aggregate-only, owner-cleared).
"""