"""Pipeline reference implementations (stdlib-only, offline, deterministic).

- ``ingest``         fixture -> validated/normalized store (quarantine, audit,
                     reconciliation, interruption recovery)
- ``collect_demo``   bounded metered collector: planner -> guard chain ->
                     ledger -> store -> completeness report
- ``replay``         time-aware historical replay with as-of joins and an
                     executable leakage before/after demonstration
- ``research``       efficiency / screening / frozen-protocol pattern reruns
- ``incident_demo``  defect injection -> detection -> containment -> repair ->
                     verification -> root cause -> recurrence prevention
"""