"""Deterministic synthetic data foundation for the sports-market-research repo.

EVERY record produced here is synthetic and labeled (``synthetic: True``,
league ``SYN-LEAGUE``, ``SYN-`` id prefixes). Nothing in this package
reconstructs a proprietary dataset or reproduces a recognizable historical
feed: teams, books, sources, and players are generic identifiers, and all
timestamps derive from a fixed epoch plus seeded offsets.

Determinism contract:
- one seeded ``random.Random`` stream per generation phase, consumed in a
  fixed, sorted iteration order;
- no wall-clock reads, no unordered set/dict iteration in output paths;
- generating twice with the same seeds yields byte-identical JSON.

Public API:
- ``load_seeds(path=None)`` -> seed configuration dict
- ``generate_dataset(seeds=None)`` -> ``Dataset`` (tables + artifact manifest)
"""

from fixtures.generator import Dataset, generate_dataset, load_seeds

__all__ = ["Dataset", "generate_dataset", "load_seeds"]