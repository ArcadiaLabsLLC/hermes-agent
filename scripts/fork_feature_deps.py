"""The fork feature map's dependency half: the feature graph's cycles, cuts and waves, and its drawing.

Split out of ``scripts/fork_feature_map.py`` so the map stays under its W0-G1 size ceiling (row
``RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM``). The map's
``build_deps`` builds a :class:`Deps` from W0-G6's domain edges through :func:`cut_cycles` and
:func:`waves_of`; its index and feature pages draw it with :func:`render_dependencies`,
:func:`render_order` and :func:`render_feature_deps`. Nothing here reads the tree.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Iterable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import god_file_domain_layers as domain

if TYPE_CHECKING:
    from scripts.fork_feature_map import Feature, Map


def strong_components(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> list[list[str]]:
    """The groups of two or more nodes that reach one another (Tarjan), each sorted, the list sorted."""
    succ: dict[str, list[str]] = defaultdict(list)
    for a, b in edges:
        succ[a].append(b)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out: list[list[str]] = []

    def visit(v: str) -> None:
        index[v] = low[v] = len(index)
        stack.append(v)
        on.add(v)
        for w in sorted(succ[v]):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            group = []
            while True:
                w = stack.pop()
                on.discard(w)
                group.append(w)
                if w == v:
                    break
            # MUTATION: keep groups of 3+ only and test_a_cycle_is_listed_cut_and_the_waves_share_no_edge reddens.
            if len(group) > 1:
                out.append(sorted(group))

    for v in sorted(nodes):
        if v not in index:
            visit(v)
    return sorted(out)


@dataclass
class Deps:
    """The feature graph and what the extraction reads from it."""

    edges: dict[tuple[str, str], list[domain.Site]]  # (importer, target) -> import sites
    layers: dict[str, str]
    cycles: list[list[str]]  # features that reach one another
    cuts: list[tuple[str, str]]  # the edges to cut first, so the rest has an order
    waves: list[list[str]]  # lowest first; no edge inside a wave
    state: dict[str, str]

    def upward(self, pair: tuple[str, str]) -> bool:
        return domain.is_upward(pair[0], pair[1], self.layers)

    def uses(self, feature: str) -> list[tuple[str, str]]:
        return [p for p in self.edges if p[0] == feature]

    def used_by(self, feature: str) -> list[tuple[str, str]]:
        return [p for p in self.edges if p[1] == feature]

    def waits_on(self, feature: str) -> list[str]:
        """The features whose doors it needs, the cut edges left out."""
        return sorted(b for a, b in self.edges if a == feature and (a, b) not in self.cuts)

    def waited_on_by(self, feature: str) -> list[str]:
        return sorted(a for a, b in self.edges if b == feature and (a, b) not in self.cuts)

    def wave(self, feature: str) -> int:
        return next(i for i, w in enumerate(self.waves, 1) if feature in w)

    def cycle(self, feature: str) -> int | None:
        return next((i for i, c in enumerate(self.cycles, 1) if feature in c), None)


#: The largest knot ``cut_cycles`` orders exactly (2^n orders tried by subset); a larger one is cut greedily.
EXACT_CUT = 16


def _cheapest_order(group: list[str], weight: dict[tuple[str, str], int]) -> list[tuple[str, str]]:
    """The edges of ``group`` whose cut costs the fewest import sites so the rest has an order (an exact
    minimum feedback arc set, by subset: a feature placed next cuts its edges to features not yet placed)."""
    n = len(group)
    w = [[weight.get((a, b), 0) for b in group] for a in group]
    full = (1 << n) - 1
    # out[v][mask]: the sites of v's edges into ``mask`` (what placing v now cuts when ``mask`` is unplaced).
    out = [[0] * (1 << n) for _ in range(n)]
    for v in range(n):
        for mask in range(1, 1 << n):
            low = (mask & -mask).bit_length() - 1
            out[v][mask] = out[v][mask & (mask - 1)] + w[v][low]
    cost = [None] * (1 << n)
    came: list[int] = [-1] * (1 << n)
    cost[0] = 0
    for mask in range(1 << n):
        if cost[mask] is None:
            continue
        for v in range(n):
            if mask >> v & 1:
                continue
            nxt = mask | 1 << v
            total = cost[mask] + out[v][full ^ nxt]
            if cost[nxt] is None or total < cost[nxt]:
                cost[nxt], came[nxt] = total, v
    order, mask = [], full
    while mask:
        order.append(came[mask])
        mask ^= 1 << came[mask]
    order.reverse()
    place = {group[v]: i for i, v in enumerate(order)}
    return sorted((a, b) for (a, b) in weight if a in place and b in place and place[b] > place[a])


def cut_cycles(nodes: list[str], edges: dict[tuple[str, str], list], layers: dict[str, str]) -> list[tuple[str, str]]:
    """The edges to cut so the features have an order: every upward edge inside a cycle (it is a defect the
    gate already counts), then, in each knot left, the cut costing the fewest import sites."""
    knots = strong_components(nodes, edges)
    inside = lambda p, groups: any(p[0] in g and p[1] in g for g in groups)  # noqa: E731
    cuts = {p for p in edges if inside(p, knots) and domain.is_upward(p[0], p[1], layers)}
    kept = {p: len(v) for p, v in edges.items() if p not in cuts}
    for group in strong_components(nodes, kept):
        if len(group) <= EXACT_CUT:
            cuts.update(_cheapest_order(group, {p: n for p, n in kept.items() if p[0] in group and p[1] in group}))
            continue
        left = {p: n for p, n in kept.items() if p[0] in group and p[1] in group}
        while knot := strong_components(group, left):
            pick = min((p for p in left if inside(p, knot)), key=lambda p: (left[p], p))
            cuts.add(pick)
            del left[pick]
    return sorted(cuts)


def waves_of(nodes: list[str], edges: Iterable[tuple[str, str]]) -> list[list[str]]:
    """Each feature's wave is one past the highest wave it waits on (an acyclic graph): wave 1 waits on
    nothing, and two features of one wave share no edge."""
    needs: dict[str, set[str]] = {n: set() for n in nodes}
    for a, b in edges:
        needs[a].add(b)
    level: dict[str, int] = {}

    def depth(n: str) -> int:
        if n not in level:
            level[n] = 1 + max((depth(d) for d in needs[n]), default=0)
        return level[n]

    out: dict[int, list[str]] = defaultdict(list)
    for n in nodes:
        out[depth(n)].append(n)
    return [sorted(out[k]) for k in sorted(out)]


def _reduced(nodes: list[str], edges: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """The acyclic ``edges`` with every edge another path already implies left out (transitive reduction)."""
    succ: dict[str, set[str]] = defaultdict(set)
    for a, b in edges:
        succ[a].add(b)

    def reach(start: str, skip: tuple[str, str]) -> set[str]:
        seen, todo = set(), [start]
        while todo:
            v = todo.pop()
            for w in succ[v]:
                if (v, w) != skip and w not in seen:
                    seen.add(w)
                    todo.append(w)
        return seen

    return {(a, b) for a, b in edges if b not in reach(a, (a, b))}


#: The fewest links an upward edge carries to be drawn (every one is in the table and on its page).
RED_MIN = 5


def _node(fid: str) -> str:
    return fid.replace("-", "_")


def _mermaid(m: Map) -> list[str]:
    """Features by layer, lowest at the bottom: the black arrows are what each waits on (implied ones left
    out), the red ones the upward reaches, labelled with their sites."""
    d = m.deps
    waits = _reduced(sorted(d.layers), {p for p in d.edges if p not in d.cuts and not d.upward(p)})
    up = sorted(p for p in d.edges if d.upward(p) and len(d.edges[p]) >= RED_MIN)
    out = ["```mermaid", "flowchart BT"]
    for layer in reversed(domain.LAYERS):
        members = [f.id for f in m.features if f.layer == layer]
        if members:
            out.append(f"  subgraph {layer}")
            out += [f"    {_node(x)}[{x}]" for x in members]
            out.append("  end")
    arrows = [f"  {_node(a)} --> {_node(b)}" for a, b in sorted(waits)]
    arrows += [f"  {_node(a)} -->|{len(d.edges[(a, b)])}| {_node(b)}" for a, b in up]
    out += arrows
    if up:
        red = ",".join(str(i) for i in range(len(waits), len(arrows)))
        out.append(f"  linkStyle {red} stroke:#d33,stroke-width:1.5px,color:#d33")
    return out + ["```"]


def _pairs(m: Map, pairs: Iterable[tuple[str, str]], other: int) -> str:
    d = m.deps
    return ", ".join(f"{p[other]} ({len(d.edges[p])}{', up' if d.upward(p) else ''})"
                     for p in sorted(pairs, key=lambda p: (-len(d.edges[p]), p))) or "nothing"


def _feature_link(fid: str) -> str:
    return f"[{fid}](fork_feature_map/{fid}.md)"


def render_dependencies(m: Map) -> list[str]:
    d = m.deps
    up = [p for p in d.edges if d.upward(p)]
    sites = sum(len(v) for v in d.edges.values())
    up_sites = sum(len(d.edges[p]) for p in up)
    out = ["", "## Feature dependencies", "",
           f"A link is one import between two features' files, function-body imports counted and `TYPE_CHECKING` "
           f"left out, exactly as W0-G6's domain arm walks them (`scripts/god_file_domain_layers.py`; the gate "
           f"reads its layers from this map's source). {len(d.edges)} feature edges carry {sites:,} links; "
           f"{len(up)} edges ({up_sites:,} links) reach UP to a higher layer (or break the plan's §4 rule: "
           f"transport never imports `snapshot`). Each is the importing feature's to remove in its rebuild "
           f"slices: its page lists the sites.", "",
           "The drawing puts each layer's features in one box, lowest at the bottom. Black arrows are what a "
           f"feature waits on once the cycles are cut (an arrow another path implies is left out); red arrows "
           f"are the upward edges of {RED_MIN} links or more, labelled with their links (every upward edge is in the "
           "table below and on its feature's page).", ""]
    out += _mermaid(m)
    out += ["", "### Cycles", ""]
    if not d.cycles:
        out.append("None.")
    for i, group in enumerate(d.cycles, 1):
        cut = [p for p in d.cuts if p[0] in group and p[1] in group]
        plain = [p for p in cut if not d.upward(p)]
        out.append(f"{i}. {len(group)} features reach one another: {', '.join(group)}. Cut first: its "
                   f"{len(cut) - len(plain)} upward edges, then "
                   + (", ".join(f"{a} → {b} ({len(d.edges[(a, b)])})" for a, b in plain) or "nothing more")
                   + " (the cut costing the fewest links).")
    out += ["", "### Every edge", "",
            "| from | layer | to | layer | links | upward |", "|---|---|---|---|---:|---|"]
    out += [f"| {a} | {d.layers[a]} | {b} | {d.layers[b]} | {len(v)} | {'**up**' if d.upward((a, b)) else ''} |"
            for (a, b), v in d.edges.items()]
    return out


def render_order(m: Map) -> list[str]:
    d = m.deps
    out = ["", "## Extraction order", "",
           "Features in dependency order, lowest first (Eternia's runbook, \"Lower layers first\"): a feature's "
           "wave is one past the highest wave it waits on, so the features of one wave share no edge and can "
           "be extracted side by side. *Waits on* are the features whose doors it needs (the cut edges left "
           "out); *state* is done (its door exists and no file of it lives outside its home), in progress (its "
           "`extraction` row in `fork-features.yaml` is open), held (that row closed with files still outside "
           "the home) or not started. The cut-check columns: files / "
           "lines, parts, fan-in and fan-out (features), upward edges it owns (links), and its cycle.", "",
           "| wave | feature | layer | state | waits on | waited on by | files / lines | parts | fan-in | "
           "fan-out | upward (links) | cycle |",
           "|---:|---|---|---|---|---|---:|---:|---:|---:|---|---|"]
    by_id = {f.id: f for f in m.features}
    for wave, members in enumerate(d.waves, 1):
        for fid in members:
            f = by_id[fid]
            mine = [p for p in m.files if p in m.owner and m.owner[p].feature == fid]
            up = [p for p in d.uses(fid) if d.upward(p)]
            cyc = d.cycle(fid)
            out.append(f"| {wave} | {_feature_link(fid)} | {f.layer} | {d.state[fid]} | "
                       f"{', '.join(d.waits_on(fid)) or 'nothing'} | {', '.join(d.waited_on_by(fid)) or 'nothing'} | "
                       f"{len(mine)} / {m.lines(mine):,} | {sum(1 for o in f.owners if o.id != fid)} | "
                       f"{len({a for a, _ in d.used_by(fid)})} | {len({b for _, b in d.uses(fid)})} | "
                       f"{len(up)} ({sum(len(d.edges[p]) for p in up)}) | {cyc or ''} |")
    return out


def render_feature_deps(m: Map, feature: Feature) -> list[str]:
    """A feature's page: its state and wave, what it uses and what uses it, and every site of its upward edges."""
    d = m.deps
    fid = feature.id
    up = [p for p in d.uses(fid) if d.upward(p)]
    out = ["", "## Dependencies", "",
           f"Extraction: {d.state[fid]}" + (f" (`{feature.extraction}`)" if feature.extraction else "")
           + f"; wave {d.wave(fid)} of the [extraction order](../fork-feature-map.md#extraction-order)"
           + (f"; in cycle {d.cycle(fid)}" if d.cycle(fid) else "") + ".", "",
           f"- Waits on: {', '.join(d.waits_on(fid)) or 'nothing'}.",
           f"- Waited on by: {', '.join(d.waited_on_by(fid)) or 'nothing'}.",
           f"- Uses (links): {_pairs(m, d.uses(fid), 1)}.",
           f"- Used by (links): {_pairs(m, d.used_by(fid), 0)}.", "",
           "### Upward edges it owns", ""]
    if not up:
        return out + ["None."]
    out.append("Imports this feature makes into a higher layer (W0-G6 counts each; the rebuild slices remove "
               "them: move the code down, publish an event or return a result):")
    for p in sorted(up, key=lambda p: (-len(d.edges[p]), p)):
        sites = defaultdict(list)
        for path, line in d.edges[p]:
            sites[path].append(line)
        out.append(f"- to **{p[1]}** ({d.layers[p[1]]}, {len(d.edges[p])}): "
                   + "; ".join(f"`{path}` {', '.join(str(n) for n in sorted(set(lines)))}"
                               for path, lines in sorted(sites.items())))
    return out
