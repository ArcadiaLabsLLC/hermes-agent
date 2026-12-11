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

from agent_runtime import yaml_io
from scripts import god_file_domain_layers as domain
from scripts.god_file_domain_layers import Home, run_imports
from scripts.god_file_scope import module_name, resolve_from
from scripts.upstream_footprint import ledger_rows

REFERENCE = "docs/agent-runtime-harness/reference"
SOURCE = f"{REFERENCE}/fork-features.yaml"
SORT = f"{REFERENCE}/fork-feature-sort.yaml"
AREAS = f"{REFERENCE}/upstream-areas.yaml"
SAME_JOBS = f"{REFERENCE}/fork-same-jobs.yaml"
LEDGER = "docs/agent-runtime-harness/planned/upstream-footprint-ledger.md"
CALLERS = f"{REFERENCE}/eternia-callers.json"
#: Where Eternia's capability map writes the export, inside an Eternia checkout.
ETERNIA_EXPORT = "docs/architecture/capability_map/hermes_calls.json"
METHOD = re.compile(r"^(?:runtime|peer)(?:\.[a-z0-9_]+)+(?:\.\*)?$")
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
FEATURE_KEYS = {"id", "name", "does", "layer", "home", "door", "truth", "paths", "calls", "rows", "parts", "extraction"}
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


# ---------------------------------------------------------------- Eternia's callers


@dataclass
class Callers:
    """Eternia's calls export: each method (or built-at-run-time head, ``x.*``) → the Eternia entries
    (capabilities, features, ``parked/<area>``) whose files make it."""

    calls: dict[str, list[str]]
    prefixes: dict[str, list[str]]

    def of(self, method: str) -> list[str]:
        """The entries that make ``method``: by name, or through a head it falls under. A name Eternia
        holds as a head without the ``.*`` (``runtime.map``, built on as ``runtime.map.set``) counts as one."""
        out = set(self.calls.get(method, ()))
        for name, ids in self.calls.items():
            if method.startswith(name + "."):
                out.update(ids)
        for head, ids in self.prefixes.items():
            if method.startswith(head[:-1]):
                out.update(ids)
        return sorted(out)


def load_callers(text: str) -> tuple[Callers | None, list[str]]:
    """The export's calls and every problem with its shape (a malformed copy draws no callers)."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, [f"{CALLERS}: not JSON ({exc})"]
    problems: list[str] = []
    out: dict[str, dict[str, list[str]]] = {}
    for key, pattern in (("calls", False), ("prefixes", True)):
        block = data.get(key) if isinstance(data, dict) else None
        if not isinstance(block, dict):
            problems.append(f"{CALLERS}: {key} is not a map of method to entry ids")
            continue
        for method, ids in block.items():
            if not METHOD.match(method) or method.endswith(".*") != pattern:
                problems.append(f"{CALLERS}: {key} names {method!r}, not a runtime.* / peer.* "
                                f"{'head ending .*' if pattern else 'method'}")
            # MUTATION: accept an empty id list and test_fork_feature_map's "a malformed eternia callers copy is a
            # problem" reddens.
            if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
                problems.append(f"{CALLERS}: {method!r} lists no Eternia entry ids")
        out[key] = block
    if problems:
        return None, problems
    return Callers(out["calls"], out["prefixes"]), []


def stale_callers(copy: str, source: str) -> list[str]:
    """The problem when the committed copy differs from the export in an Eternia checkout."""
    # MUTATION: return [] here and test_fork_feature_map's "check flags a stale eternia callers copy" reddens.
    if json.loads(copy) == json.loads(source):
        return []
    return [f"{CALLERS}: stale against the Eternia checkout's {ETERNIA_EXPORT}; "
            "run --refresh <Eternia checkout>"]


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
    """done: its door exists and no file of it lives outside its home; in progress: its extraction row is
    open; held: the row closed with files still outside the home; else not started."""
    # MUTATION: drop the outside-home test and test_extraction_state_reads_the_door_the_home_and_the_open_row
    # reddens.
    if (root / feature.door).is_file() and files and all(p.startswith(feature.home) for p in files):
        return "done"
    if feature.extraction in live:
        return "in progress"
    if feature.extraction in closed:
        return f"held: row closed, {sum(1 for p in files if not p.startswith(feature.home))} files outside its home"
    return "not started"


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


def _lines(m: Map, paths: Iterable[str]) -> int:
    return sum(m.tree.lines.get(p) or 0 for p in paths)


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


# ---------------------------------------------------------------- drawing the dependencies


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
                       f"{len(mine)} / {_lines(m, mine):,} | {sum(1 for o in f.owners if o.id != fid)} | "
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
           f"| Mapped fork files | {len(m.files)} | {_lines(m, m.files):,} |",
           f"| ... owned by a feature | {len(owned)} | {_lines(m, owned):,} |",
           f"| ... unowned | {len(unowned)} | {_lines(m, unowned):,} |"]
    out += [f"| {c} | {total[c][0]} | {total[c][1]:,} |" for c in COLUMNS]
    unreached = [p for p in owned if p.endswith(".py") and p in m.tree.text and p not in m.graph.reached
                 and m.kind(p) == NOT_SORTED]
    out += ["", f"Not reached by the import graph from the entry points and not yet sorted: {len(unreached)} files "
            f"({_lines(m, unreached):,} lines). Registered calls: {len(m.registered)}, "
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
                   f"`{f.home}`, door `{f.door}` ({door_state}) | {f.truth} | {len(mine)} / {_lines(m, mine):,} | "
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
