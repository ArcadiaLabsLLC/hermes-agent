"""The fork feature map: what each fork feature does, where it will live, its door and its files.

Row ``RT-PKG-ONE-MAP-SAYS-WHAT-EACH-FORK-FEATURE-DOES-WHERE-IT-WILL-LIVE-AND-WHICH-FILES-IT-OWNS``
(task ``TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES``). Reads the hand-written source
``docs/agent-runtime-harness/reference/fork-features.yaml`` (its header says what each field
means), the sort ``fork-feature-sort.yaml`` beside it and the tree, and writes the index
``fork-feature-map.md`` and one file table per feature under ``fork_feature_map/``. Upstream's own
areas come from the hand-written ``upstream-areas.yaml`` beside them: the index draws one row per area
(what it does, its door, the fork features it calls and that call it, the fork's edits in its files from
the footprint ledger, the fork's copies of its code), and every upstream file is held to one area.

The import graph is the plan's §2 walk (``planned/hermes-knots-and-layered-packages-2026-12-03.md``):
every import that can run, module-level and function-body alike, ``TYPE_CHECKING`` left out
(``scripts/god_file_domain_layers.run_imports``), plus a string literal naming a repo module (a
dynamic import or an entry-point string). A fork file is one not in the upstream manifest.

    python scripts/fork_feature_map.py --write    # redraw the map
    python scripts/fork_feature_map.py --check    # check the inputs; exit 1 with each problem
    python scripts/fork_feature_map.py --refresh <Eternia checkout>   # copy its calls export, redraw
    python scripts/fork_feature_map.py --check --eternia <Eternia checkout>   # also: is the copy stale?

The feature dependencies (row ``RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM``)
are that walk between features, through ``scripts/god_file_domain_layers.feature_edges``, the same edges W0-G6's
domain arm counts: the index draws them with their layers, upward edges and cycles, and the extraction order in
waves; each feature's page lists what it uses, what uses it and the sites of its upward edges.

Which Eternia capabilities use each call comes from a committed copy of Eternia's calls export
(``EterniaLauncher/docs/architecture/capability_map/hermes_calls.json``, drawn with Eternia's capability
map) at ``eternia-callers.json`` beside the source (row
``RT-PKG-EACH-FORK-FEATURE-SHOWS-WHICH-ETERNIA-CAPABILITIES-USE-ITS-CALLS``). The map needs no Eternia
checkout: without the copy the callers are left out; a malformed copy is a problem, and a stale one is
one only when ``--eternia`` names a checkout to compare it with.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_runtime.vocabulary import yaml_io
from scripts import god_file_domain_layers as domain
from scripts.fork_feature_callers import CALLERS, ETERNIA_EXPORT, Callers, load_callers, stale_callers
from scripts.fork_feature_deps import Deps, cut_cycles, render_dependencies, render_feature_deps, render_order, strong_components, waves_of
from scripts.god_file_domain_layers import Home, run_imports
from scripts.god_file_scope import module_name, resolve_from
from scripts.upstream_footprint import ledger_rows

REFERENCE = "docs/agent-runtime-harness/reference"
SOURCE = f"{REFERENCE}/fork-features.yaml"
SORT = f"{REFERENCE}/fork-feature-sort.yaml"
AREAS = f"{REFERENCE}/upstream-areas.yaml"
SAME_JOBS = f"{REFERENCE}/fork-same-jobs.yaml"
LEDGER = "docs/agent-runtime-harness/planned/upstream-footprint-ledger.md"
INDEX = f"{REFERENCE}/fork-feature-map.md"
TABLES = f"{REFERENCE}/fork_feature_map"
MANIFEST = "tests/fixtures/upstream_manifest.txt"
#: The serve-RPC method list the dispatcher registers, written by its producer
#: (``python -m tests.agent_runtime._serve_rpc_manifest --write``): it names the methods a decorator
#: scan cannot read (a name held in a constant or registered in a loop).
RPC_MANIFEST = "tests/agent_runtime/serve_rpc_manifest.expected.json"

#: The sort's kinds, the worst first: when two sort entries name one file, the worse kind wins. The words
#: are Eternia's capability map's (``EterniaLauncher/tool/monorepo/capability_map/capability_files.dart``,
#: ``kFileKinds``), so both maps read alike: needs rewrite is the runbook's badly built, good its clean.
KINDS = ("dead", "copy", "needs rewrite", "good")
NOT_SORTED = "not sorted yet"
#: Why a file is dead (owner 2026-12-11: "legacy would be a part of dead, dead reason: legacy makes more sence").
DEAD_REASONS = ("unreached", "legacy")
#: The columns a map counts, in order.
COLUMNS = (*KINDS, NOT_SORTED)
TRUTHS = ("hermes", "upstream", "backend", "machine", "none")
LAYERS = ("L0", "L1", "L2", "L3", "L4", "L5")
FEATURE_KEYS = {"id", "name", "does", "layer", "home", "door", "truth", "paths", "calls", "rows", "parts", "extraction",
                "fixed_homes"}
#: Why a file of a feature lives outside its home for good (``fixed_homes:`` in the source): the package's
#: root module, a path upstream discovers by name, an upstream data folder upstream code reads, a native
#: crate built and pinned by its own path. Row
#: ``RT-PKG-THE-FEATURE-MAP-NAMES-FILES-THAT-MUST-LIVE-OUTSIDE-THEIR-FEATURES-FOLDER``.
FIXED_HOME_REASONS = ("package root", "upstream discovery path", "upstream data folder", "native crate")
FIXED_HOME_KEYS = {"path", "reason"}
#: Where open queue rows live; a row found only under the archive is closed.
QUEUES = "Harness_Brain/20 — Active Initiatives"
ARCHIVE = "Harness_Brain/80 — Archive"
PART_KEYS = {"id", "name", "does", "paths", "calls", "rows"}
AREA_KEYS = {"id", "name", "does", "door", "paths"}
GROUP_KEYS = {"id", "side", "sort", "job", "keeps", "goes", "rec", "waits"}
GROUP_SIDES = ("fork", "upstream", "eternia")
GROUP_SORTS = ("twice", "overlap", "legacy", "read-alike")
#: Production Python outside these is a node of the import graph.
NOT_PRODUCTION = ("tests/", "scripts/", "website/", "docs/", "evals/", "skills/", "optional-skills/",
                  "Harness_Brain/", "apps/", "ui-tui/", "web/", "nix/", "docker/")
#: Where running code starts: the console scripts, the CLI and gateway mains, and every plugin.
ENTRY_FILES = ("hermes_cli/main.py", "acp_adapter/entry.py", "agent/legacy_cli.py", "run_agent.py", "cli.py",
               "gateway/run.py", "tui_gateway/entry.py")
#: A module that registers a tool or a plugin at import is reached by discovery, not an import.
DISCOVERED = re.compile(r"^(?:registry\.register\(|def register\(ctx)", re.MULTILINE)
DOTTED = re.compile(r"^[A-Za-z_][\w]*(?:\.[A-Za-z_][\w-]*)+(?::[\w.]+)?$")


# ---------------------------------------------------------------- the source


@dataclass
class Owner:
    """One feature or part: the unit that owns paths and calls."""

    id: str
    name: str
    does: str
    feature: str
    paths: list[str]
    calls: list[str]
    rows: list[str]


@dataclass
class Feature:
    id: str
    name: str
    does: str
    layer: str
    home: str
    door: str
    truth: str
    rows: list[str]
    owners: list[Owner] = field(default_factory=list)
    extraction: str = ""  # the row moving it into its home, while one is open or after it closed
    fixed_homes: dict[str, str] = field(default_factory=dict)  # path pattern -> why it lives outside the home

    def at_home(self, path: str) -> bool:
        """The file lives in the feature's home, or at a fixed home the source names with its reason."""
        return path.startswith(self.home) or any(specificity(p, path) for p in self.fixed_homes)


def _owner(raw: dict, feature: str) -> Owner:
    return Owner(raw["id"], raw.get("name", ""), " ".join(str(raw.get("does", "")).split()), feature,
                 list(raw.get("paths") or []), list(raw.get("calls") or []), list(raw.get("rows") or []))


def load_source(text: str) -> tuple[dict, list[Feature], list[str]]:
    """The source's scope block, its features, and every problem with its shape."""
    data = yaml_io.load(text) or {}
    problems: list[str] = []
    features: list[Feature] = []
    seen: set[str] = set()
    for raw in data.get("features") or []:
        problems += _shape(raw, FEATURE_KEYS, ("id", "name", "does", "layer", "home", "door", "truth"))
        feature = Feature(raw.get("id", "?"), raw.get("name", ""), " ".join(str(raw.get("does", "")).split()),
                          raw.get("layer", ""), raw.get("home", ""), raw.get("door", ""), raw.get("truth", ""),
                          list(raw.get("rows") or []), extraction=str(raw.get("extraction") or ""))
        for entry in raw.get("fixed_homes") or []:
            entry = entry if isinstance(entry, dict) else {}
            problems += [f"{feature.id}: fixed home has unknown key {k!r}" for k in entry if k not in FIXED_HOME_KEYS]
            path, reason = str(entry.get("path") or ""), str(entry.get("reason") or "")
            if not path:
                problems.append(f"{feature.id}: a fixed home names no path")
                continue
            if reason not in FIXED_HOME_REASONS:
                problems.append(f"{feature.id}: fixed home {path!r} says reason {reason!r}, not one of "
                                f"{', '.join(FIXED_HOME_REASONS)}")
                continue
            feature.fixed_homes[path] = reason
        if feature.truth not in TRUTHS:
            problems.append(f"{feature.id}: truth {feature.truth!r} is not one of {', '.join(TRUTHS)}")
        if feature.layer not in LAYERS:
            problems.append(f"{feature.id}: layer {feature.layer!r} is not one of {', '.join(LAYERS)}")
        if raw.get("paths") or raw.get("calls"):
            feature.owners.append(_owner(raw, feature.id))
        for part in raw.get("parts") or []:
            problems += _shape(part, PART_KEYS, ("id", "name", "does", "paths"))
            if not str(part.get("id", "")).startswith(feature.id + "."):
                problems.append(f"{part.get('id')}: a part's id starts with its feature's, {feature.id}.")
            feature.owners.append(_owner(part, feature.id))
        if not feature.owners:
            problems.append(f"{feature.id}: owns no paths")
        for unit in [feature.id, *(o.id for o in feature.owners if o.id != feature.id)]:
            if unit in seen:
                problems.append(f"{unit}: the id is used twice")
            seen.add(unit)
        features.append(feature)
    return data, features, problems


@dataclass
class Area:
    """One upstream area: what it does and its door; it owns upstream paths as an Owner does."""

    owner: Owner
    door: str


def load_areas(text: str) -> tuple[list[Area], list[str]]:
    """The upstream areas and every problem with their shape."""
    data = yaml_io.load(text) or {}
    areas, problems, seen = [], [], set()
    for raw in data.get("areas") or []:
        problems += _shape(raw, AREA_KEYS, ("id", "name", "does", "door", "paths"))
        area = Area(_owner(raw, "upstream"), str(raw.get("door", "")))
        if area.owner.id in seen:
            problems.append(f"{area.owner.id}: the area id is used twice")
        seen.add(area.owner.id)
        areas.append(area)
    return areas, problems


def load_same_jobs(text: str, files: Iterable[str]) -> tuple[list[dict], list[str]]:
    """The same-job groups and their problems: a bad side or sort, or a hermes path in ``goes`` that names no
    tracked file or folder (an Eternia path, ``EterniaLauncher/...``, is not checked here)."""
    data = yaml_io.load(text) or {}
    tracked = set(files)
    groups, problems = list(data.get("groups") or []), []
    for g in groups:
        problems += _shape(g, GROUP_KEYS, ("id", "side", "sort", "job", "keeps", "rec"))
        if g.get("side") not in GROUP_SIDES:
            problems.append(f"same job {g.get('id')}: side {g.get('side')!r} is not one of {', '.join(GROUP_SIDES)}")
        if g.get("sort") not in GROUP_SORTS:
            problems.append(f"same job {g.get('id')}: sort {g.get('sort')!r} is not one of {', '.join(GROUP_SORTS)}")
        for goes in g.get("goes") or []:
            path = str(goes).split(":")[0].strip()
            if path.startswith("EterniaLauncher/"):
                continue
            if path not in tracked and not (path.endswith("/") and any(f.startswith(path) for f in tracked)):
                problems.append(f"same job {g.get('id')}: {path!r} names no tracked file")
    return groups, problems


def assign_areas(upstream: list[str], areas: list[Area]) -> tuple[dict[str, Owner], list[str]]:
    """Each upstream file's area, and the problems: a file two areas own, a file no area owns, a path that
    owns nothing."""
    area_of, problems, used = assign(upstream, [a.owner for a in areas])
    problems += [f"{key.split('|')[0]}: path {key.split('|')[1]!r} owns no upstream file"
                 for key, n in used.items() if not n]
    problems += [f"{p}: an upstream file no area owns" for p in upstream if p not in area_of]
    return area_of, problems


def _shape(raw: dict, allowed: set[str], required: Iterable[str]) -> list[str]:
    name = raw.get("id", "?")
    out = [f"{name}: unknown key {k!r}" for k in raw if k not in allowed]
    out += [f"{name}: missing {k}" for k in required if not raw.get(k)]
    if "parts" in raw and raw.get("parts"):
        out += [f"{p.get('id')}: a part has no parts (two levels at most)" for p in raw["parts"] if p.get("parts")]
    return out


# ---------------------------------------------------------------- matching paths


#: A glob's tokens, and what each becomes in a regex: ``**`` any depth, ``*`` and ``?`` within one
#: segment, ``{a,b}`` either word; any other character stands for itself.
_GLOB_TOKEN = re.compile(r"\*\*|\*|\?|\{[^}]*\}|.", re.DOTALL)
_GLOB_REGEX = {
    "**": lambda t: ".*",
    "*": lambda t: "[^/]*",
    "?": lambda t: "[^/]",
    "{": lambda t: "(?:" + "|".join(re.escape(a) for a in t[1:-1].split(",")) + ")",
}


def _glob_regex(pattern: str) -> re.Pattern:
    parts = [_GLOB_REGEX.get(t[:1] if len(t) > 2 else t, re.escape)(t) for t in _GLOB_TOKEN.findall(pattern)]
    return re.compile("".join(parts) + r"\Z")


def specificity(pattern: str, path: str) -> tuple[int, int] | None:
    """How closely ``pattern`` names ``path``: exact (3) > glob (2) > folder (1, its length); None if not."""
    if pattern.endswith("/"):
        return (1, len(pattern)) if path.startswith(pattern) else None
    if any(c in pattern for c in "*?{"):
        return (2, 0) if _glob_regex(pattern).match(path) else None
    return (3, 0) if path == pattern else None


def assign(paths: Iterable[str], owners: list[Owner]) -> tuple[dict[str, Owner], list[str], dict[str, int]]:
    """Each path's owner, the problems (two owners at one rank), and how many files each pattern took."""
    taken: dict[str, Owner] = {}
    problems: list[str] = []
    used: dict[str, int] = {f"{o.id}|{p}": 0 for o in owners for p in o.paths}
    for path in paths:
        best: list[tuple[tuple[int, int], Owner, str]] = []
        for owner in owners:
            for pattern in owner.paths:
                rank = specificity(pattern, path)
                if rank is None:
                    continue
                if not best or rank > best[0][0]:
                    best = [(rank, owner, pattern)]
                elif rank == best[0][0]:
                    best.append((rank, owner, pattern))
        if not best:
            continue
        if len({o.id for _, o, _ in best}) > 1:
            problems.append(f"{path}: owned twice, by " + " and ".join(f"{o.id} ({p})" for _, o, p in best))
        taken[path] = best[0][1]
        used[f"{best[0][1].id}|{best[0][2]}"] += 1
    return taken, problems, used


def claim_calls(methods: Iterable[str], owners: list[Owner]) -> tuple[dict[str, Owner], list[str]]:
    """Each registered method's owner (the longest pattern wins) and the problems."""
    claimed: dict[str, Owner] = {}
    problems: list[str] = []
    for method in methods:
        best: list[tuple[int, Owner]] = []
        for owner in owners:
            for pattern in owner.calls:
                hit = method == pattern or (pattern.endswith(".*") and method.startswith(pattern[:-1]))
                if not hit:
                    continue
                rank = len(pattern) + (1 if method == pattern else 0)
                if not best or rank > best[0][0]:
                    best = [(rank, owner)]
                elif rank == best[0][0] and owner.id != best[0][1].id:
                    best.append((rank, owner))
        if len(best) > 1:
            problems.append(f"{method}: claimed twice, by {' and '.join(o.id for _, o in best)}")
        if best:
            claimed[method] = best[0][1]
    for owner in owners:
        for pattern in owner.calls:
            if not any(m == pattern or (pattern.endswith(".*") and m.startswith(pattern[:-1])) for m in methods):
                problems.append(f"{owner.id}: call pattern {pattern!r} matches no registered method")
    return claimed, problems


# ---------------------------------------------------------------- the tree


@dataclass
class Tree:
    """What the map reads from the repository."""

    files: list[str]  # every tracked file
    upstream: frozenset[str]  # the upstream manifest
    text: dict[str, str]  # production .py sources
    lines: dict[str, int | None]  # lines of each mapped file (None: binary)


def _git_files(root: Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, check=True)
    return sorted(p for p in out.stdout.split("\0") if p and (root / p).is_file())


def read_tree(root: Path) -> Tree:
    files = _git_files(root)
    manifest = (root / MANIFEST).read_text(encoding="utf-8-sig").splitlines()
    upstream = frozenset(line for line in manifest if line and not line.startswith("#"))
    text = {p: (root / p).read_text(encoding="utf-8", errors="replace")
            for p in files if p.endswith(".py") and not p.startswith(NOT_PRODUCTION) and p != "conftest.py"}
    return Tree(files, upstream, text, {})


def _picked(files: list[str], upstream: frozenset[str], scope: list[str], carried: list[str]) -> list[str]:
    """The mapped files: fork files under a scope root, plus the carried folders."""
    def under(path: str, roots: list[str]) -> bool:
        return any(path == r or (r.endswith("/") and path.startswith(r)) for r in roots)

    picked = [p for p in files if (p not in upstream and under(p, scope)) or under(p, carried)]
    return [p for p in picked if "/__pycache__/" not in p and not p.startswith(NOT_PRODUCTION)]


def population(tree: Tree, scope: list[str], carried: list[str], root: Path) -> list[str]:
    """The mapped files, each one's line count read into ``tree.lines``."""
    picked = _picked(tree.files, tree.upstream, scope, carried)
    for path in picked:
        if path not in tree.lines:
            data = (root / path).read_bytes()
            tree.lines[path] = None if b"\0" in data[:8192] else data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1)
    return picked


@dataclass
class Graph:
    edges: dict[str, set[str]]  # file -> the modules it names in an import (the deepest each)
    reached: set[str]  # from the entry points, packages an import runs included
    methods: dict[str, str]  # method -> file registering it
    parsed: dict[str, ast.Module] = field(default_factory=dict)  # file -> its parse


def _module_index(text: dict[str, str]) -> dict[str, str]:
    return {module_name(p): p for p in text}


def _imported_files(dotted: str, index: dict[str, str]) -> list[str]:
    """The repo files an import of ``dotted`` runs, deepest module first, then its packages."""
    parts = dotted.split(".")
    out = []
    for n in range(len(parts), 0, -1):
        hit = index.get(".".join(parts[:n]))
        if hit:
            out.append(hit)
    return out


def _methods(path: str, module: ast.Module) -> dict[str, str]:
    out = {}
    for node in ast.walk(module):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for deco in node.decorator_list:
                if (isinstance(deco, ast.Call) and getattr(deco.func, "id", getattr(deco.func, "attr", "")) == "method"
                        and deco.args and isinstance(deco.args[0], ast.Constant) and isinstance(deco.args[0].value, str)):
                    out[deco.args[0].value] = path
    return out


def build_graph(tree: Tree, keep: frozenset[str] = frozenset()) -> Graph:
    """The import graph; the parses of the files in ``keep`` are kept for the feature edges."""
    index = _module_index(tree.text)
    edges: dict[str, set[str]] = defaultdict(set)
    runs: dict[str, set[str]] = defaultdict(set)
    methods: dict[str, str] = {}
    parsed: dict[str, ast.Module] = {}
    roots = {p for p in ENTRY_FILES if p in tree.text}
    for path, source in tree.text.items():
        try:
            module = ast.parse(source, filename=path)
        except SyntaxError:
            continue
        if path in keep:
            parsed[path] = module
        named = [dotted for dotted, _line in run_imports(path, module, resolve_from)]
        named += [node.value.split(":")[0] for node in ast.walk(module)
                  if isinstance(node, ast.Constant) and isinstance(node.value, str) and DOTTED.match(node.value)]
        for dotted in named:
            for spelling in {dotted, dotted.replace("-", "_")}:
                hits = _imported_files(spelling, index)
                if hits:
                    edges[path].add(hits[0])
                    runs[path].update(hits)
        runs[path].update(_imported_files(module_name(path), index)[1:])
        if (path.startswith("plugins/") and path.endswith("/__init__.py")) or DISCOVERED.search(source):
            roots.add(path)
        if path not in tree.upstream:
            methods.update({k: v for k, v in _methods(path, module).items() if k.startswith(("runtime.", "peer."))})
    edges = {p: t - {p} for p, t in edges.items()}
    reached: set[str] = set()
    queue = deque(sorted(roots))
    while queue:
        path = queue.popleft()
        if path in reached:
            continue
        reached.add(path)
        queue.extend(runs.get(path, ()))
    return Graph(edges, reached, methods, parsed)


# ---------------------------------------------------------------- the sort


@dataclass
class Verdict:
    kind: str
    why: str
    dead: str = ""  # unreached | legacy, for a dead file
    into: str = ""  # what replaces a legacy file, or the piece a copy folds into

    @property
    def action(self) -> str:
        """What happens to the file when its feature moves, in Eternia's verdict words."""
        if self.kind == "dead":
            return "delete-dead: unreached" if self.dead == "unreached" else f"delete-dead: legacy → {self.into}"
        if self.kind == "copy":
            return f"delete-copy → {self.into}"
        return {"needs rewrite": "rewrite", "good": "move whole"}[self.kind]


def load_sort(text: str) -> tuple[list[dict], list[str]]:
    data = yaml_io.load(text) or {}
    problems = []
    entries = list(data.get("sorts") or [])
    for entry in entries:
        name = f"sort {entry.get('paths')}"
        kind = entry.get("kind")
        if kind not in KINDS:
            problems.append(f"{name}: kind {kind!r} is not one of {', '.join(KINDS)}")
        if not entry.get("why"):
            problems.append(f"{name}: says no why")
        if not entry.get("paths"):
            problems.append("a sort entry names no paths")
        if kind == "dead" and entry.get("dead") not in DEAD_REASONS:
            problems.append(f"{name}: a dead entry says why with dead: {' or '.join(DEAD_REASONS)}")
        if (kind == "copy" or entry.get("dead") == "legacy") and not entry.get("into"):
            problems.append(f"{name}: a copy or legacy entry names what replaces it (into)")
    return entries, problems


def apply_sort(paths: list[str], entries: list[dict]) -> tuple[dict[str, Verdict], list[str]]:
    """Each path's verdict and the entries' problems. The worse kind wins; within a kind, the most
    specific path."""
    out: dict[str, tuple[tuple[int, int, int], Verdict]] = {}
    problems = []
    for entry in entries:
        kind = entry.get("kind", "")
        verdict = Verdict(kind, " ".join(str(entry.get("why", "")).split()), str(entry.get("dead") or ""),
                          " ".join(str(entry.get("into") or "").split()))
        worse = len(KINDS) - KINDS.index(kind) if kind in KINDS else 0
        for pattern in entry.get("paths") or []:
            hit = False
            for path in paths:
                rank = specificity(pattern, path)
                if rank is None:
                    continue
                hit = True
                key = (worse, *rank)
                if path not in out or key > out[path][0]:
                    out[path] = (key, verdict)
            if not hit:
                problems.append(f"sort path {pattern!r} names no mapped file")
    return {p: v for p, (_, v) in out.items()}, problems


# ---------------------------------------------------------------- the map


@dataclass
class Map:
    features: list[Feature]
    files: list[str]
    owner: dict[str, Owner]
    verdict: dict[str, Verdict]
    graph: Graph
    tree: Tree
    calls: dict[str, Owner]
    problems: list[str]
    areas: list[Area] = field(default_factory=list)
    area_of: dict[str, Owner] = field(default_factory=dict)  # upstream file -> its area
    same_jobs: list[dict] = field(default_factory=list)
    callers: Callers | None = None
    registered: list[str] = field(default_factory=list)  # decorator scan and the serve-RPC manifest
    deps: Deps | None = None

    def kind(self, path: str) -> str:
        return self.verdict[path].kind if path in self.verdict else NOT_SORTED

    def counts(self, paths: Iterable[str]) -> dict[str, tuple[int, int]]:
        """``{column: (files, lines)}``."""
        files, lines = Counter(), Counter()
        for p in paths:
            files[self.kind(p)] += 1
            lines[self.kind(p)] += self.tree.lines.get(p) or 0
        return {c: (files[c], lines[c]) for c in COLUMNS}

    def lines(self, paths: Iterable[str]) -> int:
        return sum(self.tree.lines.get(p) or 0 for p in paths)

    def legacy(self, paths: list[str]) -> str:
        """Whether a feature is legacy: all, part or none of its files are dead as legacy."""
        n = sum(1 for p in paths if p in self.verdict and self.verdict[p].dead == "legacy")
        return "whole" if paths and n == len(paths) else ("part" if n else "no")


# ---------------------------------------------------------------- feature dependencies


def feature_homes(root: Path = ROOT) -> dict[str, Home]:
    """Each mapped file's feature and layer, read without drawing the map: W0-G6's domain arm reads its
    layers here (one source of layers, row
    ``RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM``)."""
    data, features, _problems = load_source((root / SOURCE).read_text(encoding="utf-8"))
    manifest = (root / MANIFEST).read_text(encoding="utf-8-sig").splitlines()
    upstream = frozenset(line for line in manifest if line and not line.startswith("#"))
    files = _picked(_git_files(root), upstream, list(data.get("scope") or []), list(data.get("carried") or []))
    owner, _twice, _used = assign(files, [o for f in features for o in f.owners])
    layer = {f.id: f.layer for f in features}
    return {p: Home(o.feature, layer[o.feature]) for p, o in owner.items() if layer[o.feature] in domain.LAYERS}


def open_rows(root: Path) -> tuple[set[str], set[str]]:
    """``(open, closed)`` row ids: a row line in an active queue note is open; one only in the archive is
    closed."""
    row = re.compile(r"^- \*\*`([A-Z0-9][A-Z0-9-]+)`", re.MULTILINE)

    def ids(folder: str) -> set[str]:
        base = root / folder
        return {i for f in (base.rglob("*.md") if base.is_dir() else ()) for i in row.findall(f.read_text(encoding="utf-8"))}

    live = ids(QUEUES)
    return live, ids(ARCHIVE) - live


def extraction_state(feature: Feature, files: list[str], live: set[str], root: Path,
                     closed: frozenset[str] = frozenset()) -> str:
    """done: its door exists and every file of it lives in its home or at a named fixed home; in progress: its
    extraction row is open; held: the row closed with files still outside the home; else not started."""
    # MUTATION: drop the outside-home test and test_extraction_state_reads_the_door_the_home_and_the_open_row
    # reddens; read every file as at home and test_a_file_with_no_fixed_home_still_holds_its_feature reddens.
    if (root / feature.door).is_file() and files and all(feature.at_home(p) for p in files):
        return "done"
    if feature.extraction in live:
        return "in progress"
    if feature.extraction in closed:
        return f"held: row closed, {sum(1 for p in files if not feature.at_home(p))} files outside its home"
    return "not started"


def fixed_home_problems(features: list[Feature], owner: dict[str, Owner], verdict: dict[str, Verdict]) -> list[str]:
    """A fixed home names files of its own feature, none of them sorted dead: a dead file is deleted, not
    given a home."""
    problems = []
    for feature in features:
        for pattern in feature.fixed_homes:
            hit = [p for p, o in owner.items() if o.feature == feature.id and specificity(pattern, p)]
            if not hit:
                problems.append(f"{feature.id}: fixed home {pattern!r} names no file of the feature")
            problems += [f"{feature.id}: fixed home {pattern!r} names {p}, sorted dead" for p in hit
                         if p in verdict and verdict[p].kind == "dead"]
    return problems


def build_deps(features: list[Feature], owner: dict[str, Owner], parsed: dict[str, ast.Module],
               root: Path, live: set[str], closed: frozenset[str] = frozenset()) -> Deps:
    layers = {f.id: f.layer for f in features if f.layer in domain.LAYERS}
    homes = {p: Home(o.feature, layers[o.feature]) for p, o in owner.items() if o.feature in layers}
    edges = domain.feature_edges(homes, parsed.get, module_name, resolve_from)
    nodes = sorted(layers)
    cuts = cut_cycles(nodes, edges, layers)
    waves = waves_of(nodes, [p for p in edges if p not in cuts])
    files: dict[str, list[str]] = defaultdict(list)
    for p, o in owner.items():
        files[o.feature].append(p)
    state = {f.id: extraction_state(f, files[f.id], live, root, closed) for f in features}
    return Deps(edges, layers, strong_components(nodes, edges), cuts, waves, state)


def draw(root: Path = ROOT) -> Map:
    data, features, problems = load_source((root / SOURCE).read_text(encoding="utf-8"))
    tree = read_tree(root)
    files = population(tree, list(data.get("scope") or []), list(data.get("carried") or []), root)
    owners = [o for f in features for o in f.owners]
    owner, owned_twice, used = assign(files, owners)
    problems += owned_twice
    problems += [f"{key.split('|')[0]}: path {key.split('|')[1]!r} owns no file" for key, n in used.items() if not n]
    graph = build_graph(tree, frozenset(owner))
    registered = set(graph.methods)
    if (root / RPC_MANIFEST).is_file():
        listed = json.loads((root / RPC_MANIFEST).read_text(encoding="utf-8")).get("methods") or []
        registered.update(x for x in listed if str(x).startswith(("runtime.", "peer.")))
    calls, call_problems = claim_calls(sorted(registered), owners)
    problems += call_problems
    entries, sort_problems = load_sort((root / SORT).read_text(encoding="utf-8")) if (root / SORT).is_file() else ([], [])
    verdict, applied = apply_sort(files, entries)
    problems += sort_problems + applied
    problems += fixed_home_problems(features, owner, verdict)
    for path, v in verdict.items():
        if v.kind == "dead" and v.dead == "unreached" and path in graph.reached:
            problems.append(f"{path}: sorted dead but the import graph reaches it")
    areas, area_of = [], {}
    if (root / AREAS).is_file():
        areas, area_problems = load_areas((root / AREAS).read_text(encoding="utf-8"))
        problems += area_problems
        carried = list(data.get("carried") or [])
        upstream = [p for p in tree.files if p in tree.upstream and "/__pycache__/" not in p
                    and not any(p.startswith(c) for c in carried)]
        area_of, area_problems = assign_areas(upstream, areas)
        problems += area_problems
    same_jobs = []
    if (root / SAME_JOBS).is_file():
        same_jobs, group_problems = load_same_jobs((root / SAME_JOBS).read_text(encoding="utf-8"), tree.files)
        problems += group_problems
    callers = None
    if (root / CALLERS).is_file():
        callers, caller_problems = load_callers((root / CALLERS).read_text(encoding="utf-8"))
        problems += caller_problems
    live, closed = open_rows(root)
    problems += [f"{f.id}: extraction row {f.extraction} is in no queue note" for f in features
                 if f.extraction and f.extraction not in live | closed]
    deps = build_deps(features, owner, graph.parsed, root, live, frozenset(closed))
    return Map(features, files, owner, verdict, graph, tree, calls, problems, areas, area_of, same_jobs, callers,
               sorted(registered), deps)


def _feature_of(m: Map, path: str) -> str | None:
    o = m.owner.get(path)
    return o.feature if o else None


def importers(m: Map) -> dict[str, set[str]]:
    back: dict[str, set[str]] = defaultdict(set)
    for src, targets in m.graph.edges.items():
        for t in targets:
            if t != src:
                back[t].add(src)
    return back


def _area(path: str) -> str:
    return path.split("/")[0] + "/" if "/" in path else path


_NAMED = re.compile(r"[\"'`]((?:runtime|peer)(?:\.[a-z0-9_]+)+)[\"'`]")
_PATHISH = re.compile(r"[A-Za-z_.][\w.-]*(?:/[\w.-]+)+/?")


def area_rows(m: Map) -> dict[str, dict]:
    """Per upstream area: the fork features its files import, the fork features importing its files, the
    fork's edits in its files (from the footprint ledger) and the fork files sorted as copies of its code."""
    rows = {a.owner.id: {"calls": Counter(), "called_by": Counter(), "edits": [0, 0, 0], "copies": []}
            for a in m.areas}
    mapped = set(m.files)
    for src, targets in m.graph.edges.items():
        for t in targets:
            if src in m.area_of and t in mapped and t not in m.tree.upstream:
                rows[m.area_of[src].id]["calls"][_feature_of(m, t) or "(unowned)"] += 1
            if src in mapped and t in m.area_of:
                rows[m.area_of[t].id]["called_by"][_feature_of(m, src) or "(unowned)"] += 1
    ledger = ROOT / LEDGER
    for path, cells in (ledger_rows(ledger.read_text(encoding="utf-8")) if ledger.is_file() else {}).items():
        if path in m.area_of:
            edits = rows[m.area_of[path].id]["edits"]
            edits[0] += 1
            edits[1] += int(cells.get("added") or 0)
            edits[2] += int(cells.get("deleted") or 0)
    for path, v in sorted(m.verdict.items()):
        if v.kind != "copy":
            continue
        hit = set()
        for token in _PATHISH.findall(v.into):
            if token in m.area_of:
                hit.add(m.area_of[token].id)
            elif token.endswith("/"):
                hit.update(o.id for p, o in m.area_of.items() if p.startswith(token))
        for aid in sorted(hit):
            rows[aid]["copies"].append(path)
    return rows


def _links(counts: Counter) -> str:
    return ", ".join(f"{k} ({n})" for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _fl(pair: tuple[int, int]) -> str:
    return f"{pair[0]} / {pair[1]:,}"


def _counts_line(counts: dict[str, tuple[int, int]]) -> str:
    return "; ".join(f"{c} {_fl(counts[c])}" for c in COLUMNS)


def render_table(m: Map, feature: Feature, back: dict[str, set[str]]) -> str:
    mine = [p for p in m.files if p in m.owner and m.owner[p].feature == feature.id]
    rows = []
    for path in mine:
        o = m.owner[path]
        v = m.verdict.get(path)
        users = sorted({_feature_of(m, s) or ("upstream" if s in m.tree.upstream else "other")
                        for s in back.get(path, ()) if _feature_of(m, s) != feature.id})
        from_up = Counter(_area(s) for s in back.get(path, ()) if s in m.tree.upstream)
        lines = m.tree.lines.get(path)
        rows.append(f"| `{path}` | {o.id.removeprefix(feature.id + '.') if o.id != feature.id else ''} | "
                    f"{'bin' if lines is None else lines} | {m.kind(path)} | "
                    f"{_cell(v.action) if v else ''} | {_cell(v.why) if v else ''} | {', '.join(users)} | "
                    f"{', '.join(f'{a} ({n})' for a, n in sorted(from_up.items()))} |")
    head = [f"# {feature.name}", "",
            f"Generated by `python scripts/fork_feature_map.py --write` from [`fork-features.yaml`](../fork-features.yaml) "
            f"and [`fork-feature-sort.yaml`](../fork-feature-sort.yaml). Do not edit: change the source and redraw. "
            f"Index: [the fork feature map](../fork-feature-map.md#{feature.id}).", "",
            f"`{feature.id}` · {feature.layer} · home `{feature.home}` · door `{feature.door}` · truth {feature.truth}"
            f" · legacy: {m.legacy(mine)}", "",
            feature.does, ""]
    for o in feature.owners:
        if o.id != feature.id:
            head.append(f"- **{o.id.removeprefix(feature.id + '.')}** ({o.name}): {o.does}")
    if feature.owners[0].id != feature.id:
        head.append("")
    head.append("Kinds (files / lines): " + _counts_line(m.counts(mine)) + ".")
    if feature.fixed_homes:
        head += ["", "Fixed homes (outside the home for good, read as home for the done state):"]
        head += [f"- `{p}`: {r}" for p, r in feature.fixed_homes.items()]
    served = sorted(meth for meth, o in m.calls.items() if o.feature == feature.id)
    if served:
        head += ["", "Calls it serves" + (", with the Eternia entries that make each (`eternia-callers.json`):"
                                          if m.callers else " (no Eternia callers copy: callers not shown):")]
        head += [f"- `{meth}`" + (f": {', '.join(m.callers.of(meth)) or 'no Eternia caller'}" if m.callers else "")
                 for meth in served]
    head += render_feature_deps(m, feature)
    head += ["", "## Files", "", "| file | part | lines | kind | verdict | why | used by | reached from upstream by |",
             "|---|---|---:|---|---|---|---|---|"]
    return "\n".join(head + rows) + "\n"


def render_index(m: Map, back: dict[str, set[str]]) -> str:
    owned = [p for p in m.files if p in m.owner]
    unowned = [p for p in m.files if p not in m.owner]
    total = m.counts(owned)
    out = ["# Fork feature map", "",
           "Generated by `python scripts/fork_feature_map.py --write` from [`fork-features.yaml`](fork-features.yaml) "
           "(written by hand), [`fork-feature-sort.yaml`](fork-feature-sort.yaml) (the sort) and the tree. Do not edit: "
           "change the source and redraw; `--check` checks the inputs. Row "
           "`RT-PKG-ONE-MAP-SAYS-WHAT-EACH-FORK-FEATURE-DOES-WHERE-IT-WILL-LIVE-AND-WHICH-FILES-IT-OWNS`; plan "
           "[`hermes-knots-and-layered-packages-2026-12-03.md`](../planned/hermes-knots-and-layered-packages-2026-12-03.md).",
           "",
           "Each fork feature is one folder (its home) whose `__init__.py` is its door: the facade upstream's "
           "`AGENTS.md` describes (\"Packages and Python shape\"). Upstream code reaches a feature only through its "
           "door. A file's kind is its sort, in the words of Eternia's capability map: dead, copy, needs rewrite "
           "(Eternia's `docs/agent_context/WEAKNESS_ESCALATION.md` signals: the runbook's badly built), good (clean) "
           "or not sorted yet. The verdict says what happens to it when its feature moves: move whole, rewrite, "
           "`delete-dead: unreached` (nothing running reaches it), `delete-dead: legacy → X` (an old way still "
           "running; X replaces it) or `delete-copy → X`. The legacy column says whether all, part or none of a "
           "feature is legacy.", "",
           "## Totals", "",
           "| | files | lines |", "|---|---:|---:|",
           f"| Mapped fork files | {len(m.files)} | {m.lines(m.files):,} |",
           f"| ... owned by a feature | {len(owned)} | {m.lines(owned):,} |",
           f"| ... unowned | {len(unowned)} | {m.lines(unowned):,} |"]
    out += [f"| {c} | {total[c][0]} | {total[c][1]:,} |" for c in COLUMNS]
    unreached = [p for p in owned if p.endswith(".py") and p in m.tree.text and p not in m.graph.reached
                 and m.kind(p) == NOT_SORTED]
    out += ["", f"Not reached by the import graph from the entry points and not yet sorted: {len(unreached)} files "
            f"({m.lines(unreached):,} lines). Registered calls: {len(m.registered)}, "
            f"{len(m.calls)} claimed by a feature.", "",
            "## Features", "",
            "Counts are files / lines.", "",
            "| feature | layer | does | home and door | truth | files / lines | "
            + " | ".join(COLUMNS) + " | legacy | calls | rows |",
            "|---|---|---|---|---|---:|" + "---:|" * len(COLUMNS) + "---|---:|---|"]
    for f in m.features:
        mine = [p for p in owned if m.owner[p].feature == f.id]
        counts = m.counts(mine)
        ncalls = sum(1 for o in m.calls.values() if o.feature == f.id)
        door_state = "exists" if (ROOT / f.door).exists() else "to make"
        out.append(f"| <a id=\"{f.id}\"></a>[{f.name}](fork_feature_map/{f.id}.md) `{f.id}` | {f.layer} | {_cell(f.does)} | "
                   f"`{f.home}`, door `{f.door}` ({door_state}) | {f.truth} | {len(mine)} / {m.lines(mine):,} | "
                   + " | ".join(_fl(counts[c]) for c in COLUMNS)
                   + f" | {m.legacy(mine)} | {ncalls} | {', '.join(f'`{r}`' for r in f.rows)} |")
    out += render_dependencies(m)
    out += render_order(m)
    out += ["", "## Upstream areas", "",
            "Upstream's own code, one row per area, from the hand-written [`upstream-areas.yaml`](upstream-areas.yaml): "
            "area level only, since the fork neither owns nor sorts upstream code and each area's `AGENTS.md` is the "
            "authority on its layout. Fork lines inside upstream files are not features. *Calls* counts the links "
            "from the area's files to fork files, per fork feature (a link is one file importing one file; "
            "function-body imports counted): each is a door that feature's facade must offer once its code moves. "
            "*Called by* counts the links from fork features into the area. *Fork edits* are the upstream files the "
            "fork still edits, from the [footprint ledger](../planned/upstream-footprint-ledger.md) (`[up-fp]`). "
            "*Our copies* are fork files sorted `delete-copy` into one of the area's files.", "",
            "| area | does | door | calls fork features (links) | called by fork features (links) | fork edits "
            "(files, +/-) | our copies (files) |",
            "|---|---|---|---|---|---|---|"]
    rows = area_rows(m)
    for area in m.areas:
        row = rows[area.owner.id]
        out.append(f"| <a id=\"up-{area.owner.id}\"></a>{area.owner.name} `{area.owner.id}` | {_cell(area.owner.does)} | "
                   f"{', '.join(f'`{d.strip()}`' for d in area.door.split(','))} | {_links(row['calls'])} | "
                   f"{_links(row['called_by'])} | "
                   + (f"{row['edits'][0]} (+{row['edits'][1]:,} / -{row['edits'][2]:,})" if row['edits'][0] else "")
                   + " | " + ", ".join(f"`{p}`" for p in row["copies"]) + " |")
    out += ["", "## Same job twice", "",
            "Jobs the fork does twice (fork), does again beside upstream (upstream) or that Hermes and Eternia both do "
            "(eternia), from the hand-written [`fork-same-jobs.yaml`](fork-same-jobs.yaml): *twice* is the same job "
            "with both sides live, *overlap* one side could be built on the other, *legacy* an old way kept beside a "
            "newer one, *read-alike* different jobs whose words read alike (their `does` lines are fixed). *Goes* is "
            "the losing side; whole losing files are also marked in the sort, and Eternia's losers are listed for "
            "Eternia's own lanes.", "",
            "| group | side | sort | job | keeps | goes | recommendation |", "|---|---|---|---|---|---|---|"]
    for g in m.same_jobs:
        goes = "<br>".join(_cell(str(x)) for x in g.get("goes") or [])
        rec = " ".join(str(g.get("rec", "")).split()) + (f" Waits: {' '.join(str(g['waits']).split())}." if g.get("waits") else "")
        out.append(f"| `{g.get('id')}` | {g.get('side')} | {g.get('sort')} | {_cell(' '.join(str(g.get('job', '')).split()))} | "
                   f"{_cell(' '.join(str(g.get('keeps', '')).split()))} | {goes} | {_cell(rec)} |")
    out += _caller_sections(m)
    unclaimed = sorted(set(m.registered) - set(m.calls))
    out += ["", "## Calls no feature claims", "",
            (", ".join(f"`{x}`" for x in unclaimed) if unclaimed else "None.") , "",
            "## Unowned files", ""]
    out += [f"- `{p}` ({m.tree.lines.get(p) or 0} lines)" for p in unowned] or ["None."]
    return "\n".join(out) + "\n"


def _caller_sections(m: Map) -> list[str]:
    """The two lists drawn from Eternia's callers copy: calls Eternia makes that nothing here serves, and
    calls served here that Eternia never makes (peer.* counted apart: other Hermes instances make them)."""
    if m.callers is None:
        return ["", "## Eternia's calls", "", f"No `{Path(CALLERS).name}` copy: run `--refresh <Eternia checkout>`."]
    served = set(m.registered)
    unserved = sorted(meth for meth in m.callers.calls
                      if meth not in served and not any(x.startswith(meth + ".") for x in served))
    unserved += sorted(head for head in m.callers.prefixes
                       if not any(s.startswith(head[:-1]) for s in served))
    named = {node for text in m.tree.text.values() for node in _NAMED.findall(text)}
    unused = [meth for meth in sorted(served) if not m.callers.of(meth)]
    peer = [meth for meth in unused if meth.startswith("peer.")]
    unused = [meth for meth in unused if not meth.startswith("peer.")]
    used = len(served) - len(unused) - len(peer)
    out = ["", "## Eternia's calls", "",
           f"From [`{Path(CALLERS).name}`]({Path(CALLERS).name}), the copy of Eternia's calls export (Eternia's "
           f"capability map, `EterniaLauncher/{ETERNIA_EXPORT}`): Eternia makes {len(m.callers.calls)} calls by "
           f"name and {len(m.callers.prefixes)} built at run time from a head (`x.*`); {used} of the "
           f"{len(served)} served calls are made by Eternia. Each feature's table lists its calls with the Eternia "
           f"entries that make them. RPC methods are the wiring ([runbook](fork-extraction-runbook.md#what-differs-in-hermes)).",
           "", "## Calls Eternia uses that no feature serves", "",
           "Made by Eternia (or listened for), registered as no serve-RPC method. *Named in Hermes* means the "
           "name is in Hermes's Python, most often an event Hermes pushes; *named nowhere* is a retired call, "
           "an upstream one or a typo. Each with the Eternia entries that make it.", ""]

    def _line(meth: str) -> str:
        where = "named in Hermes" if meth in named or (meth.endswith(".*") and any(
            x.startswith(meth[:-1]) for x in named)) else "named nowhere"
        ids = m.callers.calls.get(meth) or m.callers.prefixes.get(meth) or []
        return f"- `{meth}` ({where}): {', '.join(ids)}"

    # MUTATION: drop the unserved lines and test_fork_feature_map's "an unserved eternia call is listed" reddens.
    out += [_line(meth) for meth in unserved] or ["None."]
    unclaimed = sorted(meth for meth in m.callers.calls if meth in served and meth not in m.calls)
    if unclaimed:
        out += ["", "Registered but claimed by no feature's `calls:` (see *Calls no feature claims*): "
                + ", ".join(f"`{meth}`" for meth in unclaimed) + "."]
    out += ["", "## Calls served that Eternia never uses", "",
            f"Registered here, made by no Eternia entry, by name or by a head. Not dead by that alone: the TUI, "
            f"another Hermes or a test may make them; one that looks dead is sorted in "
            f"[`fork-feature-sort.yaml`](fork-feature-sort.yaml) as the runbook says. Besides these, {len(peer)} "
            f"`peer.*` calls are served to other Hermes instances.", ""]
    out += [f"- `{meth}` ({m.calls[meth].id if meth in m.calls else 'no feature'})" for meth in unused] or ["None."]
    return out


def outputs(m: Map) -> dict[str, str]:
    back = importers(m)
    out = {INDEX: render_index(m, back)}
    for f in m.features:
        out[f"{TABLES}/{f.id}.md"] = render_table(m, f, back)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", action="store_true", help="redraw the map")
    group.add_argument("--check", action="store_true", help="check the inputs; exit 1 on any problem")
    group.add_argument("--refresh", metavar="ETERNIA", help="copy the calls export from this Eternia checkout, "
                       "then redraw")
    parser.add_argument("--eternia", metavar="ETERNIA", help="with --check: an Eternia checkout to compare the "
                        "callers copy with")
    args = parser.parse_args(argv)
    if args.refresh:
        text = (Path(args.refresh) / ETERNIA_EXPORT).read_text(encoding="utf-8")
        _callers, bad = load_callers(text)
        if bad:
            print("\n".join(f"PROBLEM {b}" for b in bad))
            return 1
        (ROOT / CALLERS).write_text(text, encoding="utf-8", newline="\n")
        print(f"copied {ETERNIA_EXPORT} to {CALLERS}")
    m = draw(ROOT)
    if args.check and args.eternia and (ROOT / CALLERS).is_file():
        source = Path(args.eternia) / ETERNIA_EXPORT
        m.problems += (stale_callers((ROOT / CALLERS).read_text(encoding="utf-8"), source.read_text(encoding="utf-8"))
                       if source.is_file() else [f"--eternia: no {ETERNIA_EXPORT} in {args.eternia}"])
    for problem in m.problems:
        print(f"PROBLEM {problem}")
    if args.write or args.refresh:
        written = outputs(m)
        (ROOT / TABLES).mkdir(parents=True, exist_ok=True)
        for stale in (ROOT / TABLES).glob("*.md"):
            if f"{TABLES}/{stale.name}" not in written:
                stale.unlink()
        for path, text in written.items():
            (ROOT / path).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {INDEX} and {len(m.features)} feature tables")
    return 1 if m.problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
