"""W0-G6's feature-order arm: no new import runs against the features' written order.

Row ``RT-PKG-THE-FEATURES-HAVE-ONE-WRITTEN-ORDER-AND-NO-NEW-IMPORT-RUNS-AGAINST-IT`` (task
``TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES``; owner 2026-12-20: "make sure the tangle can't grow back"). The fork
feature map's source, ``docs/agent-runtime-harness/reference/fork-features.yaml``, writes one ``order:`` list, lowest
first: every feature once, never down a layer (``fork_feature_deps.order_problems`` checks it when the source loads).
An import from a feature into one ranked ABOVE it runs against that order. The domain arm counts edges that reach up
a layer and the sideways arm edges inside today's cycles; this arm sees an edge inside one layer before it closes a
cycle, so the knot cannot grow back. The walk is the domain arm's (``god_file_domain_layers.feature_edges``:
module-level and function-body imports, ``TYPE_CHECKING`` left out), and the map's ``Deps.cuts`` are exactly these
edges (:func:`against`), so the drawing and the gate agree.

The order was seeded on 2026-12-20 from the L2 knot's cheapest order (an exact minimum feedback arc set over its
import sites), checked the minimum for the tree as it stood. A feature the order does not list ranks above every
listed one, the unlisted ones by name (the source load reports each), so the order is always total and the map's waves
always exist.

The baseline is a count per ``importer feature|target feature`` in ``tests/fixtures/import_layers_grandfathered.json``
under ``against_order``, EXACT and shrink-only as the domain arm's is (``god_file_domain_layers.compare``): a new
against-order edge is NEW, a higher count GREW, a lower count or a gone pair STALE until the same commit lowers its row
(``python scripts/god_file_probe.py --write-fixtures``). Baselined 2026-12-20 at the day's numbers when the arm was
added: a new check, not a raised one. Reordering the list to make an edge legal is a ruling, not a fix.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence, TypeVar

#: The fixture key this arm's baseline lives under.
FIXTURE_KEY = "against_order"

S = TypeVar("S")


def against(edges: Iterable[tuple[str, str]], order: Sequence[str]) -> list[tuple[str, str]]:
    """The edges whose target ranks above their importer in ``order`` (lowest first), sorted."""
    edges = list(edges)
    unlisted = sorted({f for pair in edges for f in pair} - set(order))
    rank = {feature: i for i, feature in enumerate([*order, *unlisted])}
    # MUTATION: drop ``rank[b] > rank[a]`` and test_the_order_arm_counts_an_edge_up_the_order_and_a_new_one_fails
    # reddens (an edge down the order is counted); with ``<`` it reddens too (only edges down the order count).
    return sorted((a, b) for a, b in edges if a != b and rank[b] > rank[a])


def census(edges: Mapping[tuple[str, str], list[S]], order: Sequence[str]) -> dict[str, list[S]]:
    """``{"importer feature|target feature": [sites]}`` for every edge against the written order."""
    return {f"{a}|{b}": edges[(a, b)] for a, b in against(edges, order)}
