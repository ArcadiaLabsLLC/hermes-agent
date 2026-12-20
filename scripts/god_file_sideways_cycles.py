"""W0-G6's sideways-cycle arm: no new import between two features of one layer closes or widens a feature cycle.

Row ``RT-PKG-A-NEW-SIDEWAYS-IMPORT-THAT-CLOSES-A-FEATURE-CYCLE-IS-CAUGHT`` (task
``TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES``; owner 2026-12-20: same-layer import cycles get a shrink-only check). The
domain arm (``god_file_domain_layers``) counts only edges that reach UP; an edge between two features of one layer is
not upward, so a cycle such edges close grew unseen. This arm reads the domain arm's edges
(``god_file_domain_layers.feature_edges``: module-level and function-body imports, ``TYPE_CHECKING`` left out) and
the map's cycles (``fork_feature_deps.strong_components``, the groups the map's "Cycles" list draws), so the map and
the gate agree, and counts every import site of an edge whose two features share a layer and sit in one cycle.

The baseline is a count per ``importer feature|target feature`` in ``tests/fixtures/import_layers_grandfathered.json``
under ``sideways_cycles``, EXACT and shrink-only as the domain arm's is (``god_file_domain_layers.compare``): an edge
that closes or joins a cycle is a new pair, NEW; a higher count GREW; a lower count or a gone pair (a cycle broken) is
STALE until the same commit lowers its row (``python scripts/god_file_probe.py --write-fixtures``). Baselined
2026-12-20 at the day's numbers when the arm was added: a new check, not a raised one.
"""

from __future__ import annotations

from typing import Mapping

try:  # imported as ``scripts.god_file_sideways_cycles`` (the gates)
    from scripts.fork_feature_deps import strong_components
    from scripts.god_file_domain_layers import Site
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    from fork_feature_deps import strong_components
    from god_file_domain_layers import Site

#: The fixture key this arm's baseline lives under.
FIXTURE_KEY = "sideways_cycles"


def census(edges: Mapping[tuple[str, str], list[Site]], layers: Mapping[str, str]) -> dict[str, list[Site]]:
    """``{"importer feature|target feature": [sites]}`` for every same-layer edge inside a feature cycle."""

    group_of = {feature: i for i, group in enumerate(strong_components(sorted(layers), edges)) for feature in group}
    out: dict[str, list[Site]] = {}
    for (a, b), sites in sorted(edges.items()):
        # MUTATION: drop ``layers[a] == layers[b]`` and test_fork_import_layers's
        # test_the_sideways_arm_counts_a_same_layer_cycle_and_a_new_one_fails reddens (the upward edge is counted).
        if a in group_of and group_of[a] == group_of.get(b) and layers[a] == layers[b]:
            out[f"{a}|{b}"] = sites
    return out
