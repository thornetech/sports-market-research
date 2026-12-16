# Runbooks

Operational runbooks for the reference implementation's demonstration
systems. These describe the **offline demo collector** and the integrity
tooling — not production services (none are published; see
[ADR-006](../decision-records/006-what-we-deliberately-dont-ship.md)).

- [collector-operations.md](collector-operations.md) — start, status, halt,
  recover, expire, and the budget/ceiling guarantees for the bounded demo
  collector.

The original production collector used systemd user timers with linger and a
two-layer graceful shutdown; that orchestration is out of scope for this
reference repository, which is oneshot-by-design and offline.