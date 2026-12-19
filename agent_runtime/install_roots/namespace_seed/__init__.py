"""``hermes namespace seed`` — Developer Edition machinery, kept out of the bundled closure.

- ``seed``: ``hermes namespace seed``: checks the allowlists, plans what a new namespace copies from a source and
  does the one-time copy.
- ``instances``: carries a source's hired and canonical persona instances into the new namespace, paths rebased
  and live bindings cleared.
- ``shipped``: writes this build's own reference for a shipped agent instead of copying its definition into the
  new namespace.
- ``readers``: the two agent answers the seed's caller hands in (placed instance ids, a shipped agent's reference), so
  install-roots reads no agent or office code.
- ``superseded``: the ``SEEDED_INTO.json`` marker a seed source keeps so a reader learns where its data went.
"""

from __future__ import annotations

from .readers import SeedReaders
from .seed import (
    BORROWED,
    HOME_SEED,
    MEMORIES,
    NEVER_SEED,
    ROOT_SEED,
    RULED_OUT,
    SECRET_WORD_NAME,
    SHARED_SEED,
    STORE_SEED,
    SeedPlan,
    SkipReason,
    allowlist_violations,
    plan_seed,
    seed,
)

__layer__ = "lanes"

__all__ = [
    "BORROWED", "HOME_SEED", "MEMORIES", "NEVER_SEED", "ROOT_SEED", "RULED_OUT", "SECRET_WORD_NAME",
    "SHARED_SEED", "STORE_SEED", "SeedPlan", "SeedReaders", "SkipReason", "allowlist_violations", "plan_seed", "seed",
]
