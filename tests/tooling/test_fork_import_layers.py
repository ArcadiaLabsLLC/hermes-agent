"""W0-G6 — the fork's import graph points DOWN its layers, and never through a back door.

Plan: ``docs/agent-runtime-harness/archive/god-file-program-2026-09-24.md`` rule
16 and §2.4. Layers, lowest first: ``models`` -> ``policy`` -> ``stores`` ->
``lanes`` -> ``wiring`` (``scripts/god_file_probe.py::LAYERS``).

* Every module under ``agent_runtime/``, ``hermes_cli/harness_parts/``,
  ``plugins/eternia-harness/`` and every fork-only tree under ``agent/`` and
  ``tools/`` (``probe.layered_roots``: DISCOVERED as a directory holding no
  upstream file, never listed here) declares its layer — ``__layer__`` in the module,
  or its package ``__init__``'s ``__layers__`` map — or is grandfathered until
  its lane opens it (the list only shrinks).
* A declared module imports only same-or-lower declared layers. The layer is
  read at RUNTIME from the imported module (POSITIVE: the value is bound, not
  merely spelled); the source walk only ENUMERATES which modules declare one.
* No other harness part imports the entry, ``hermes_cli.harness_parts.entry`` (grandfathered sites shrink).
* No fork module imports a ``_private`` name from an upstream module (the
  second-door rule made mechanical; grandfathered sites shrink). The source
  updater and single-dependency operations have exact release-merge contracts.
* The fork's features only import DOWNWARD through their layers on the fork
  feature map (``docs/agent-runtime-harness/reference/fork-features.yaml``; a
  part has its feature's), function-body imports counted and ``TYPE_CHECKING``
  left out (``scripts/god_file_domain_layers.py``; rows
  ``RT-PKG-THE-RUNTIMES-PACKAGES-ONLY-IMPORT-DOWNWARD-COUNTING-LATE-IMPORTS`` and
  ``RT-PKG-ONE-DRAWING-SHOWS-WHICH-FORK-FEATURE-LEANS-ON-WHICH-AND-IN-WHAT-ORDER-TO-EXTRACT-THEM``):
  today's upward sites are counted per ``importer feature|target feature``
  under ``domain_upward`` and the count is exact, so a removed site leaves the
  baseline in the same commit. Re-baselined once on 2026-12-11 when the arm
  moved from the plan's §5.1 table to the map's layers (owner: "Yes, switch
  it"; the arm's docstring says why); from there it only falls.

* Fork code in one feature reaches another feature only through its door (the runbook's "Other features
  reach only facades too"; ``scripts/god_file_door_only.py``, row
  ``RT-PKG-FORK-CODE-REACHES-ANOTHER-FEATURE-ONLY-THROUGH-ITS-DOOR``): every import of another feature's
  file that is not its ``door`` (or, for plugin-doors, a published plugin door) is counted per
  ``importer feature|target feature`` under ``door_only``, exact and shrink-only.

* No new import between two features of one layer closes or widens a feature cycle (owner 2026-12-20;
  ``scripts/god_file_sideways_cycles.py``, row ``RT-PKG-A-NEW-SIDEWAYS-IMPORT-THAT-CLOSES-A-FEATURE-CYCLE-IS-CAUGHT``):
  every same-layer edge inside a group of the map's ``strong_components`` is counted per
  ``importer feature|target feature`` under ``sideways_cycles``, exact and shrink-only.

* No new import runs against the features' written order (owner 2026-12-20, "make sure the tangle can't grow back";
  ``scripts/god_file_feature_order.py``, row ``RT-PKG-THE-FEATURES-HAVE-ONE-WRITTEN-ORDER-AND-NO-NEW-IMPORT-RUNS-AGAINST-IT``):
  an edge from a feature into one the ``order:`` list ranks above it is counted per
  ``importer feature|target feature`` under ``against_order``, exact and shrink-only. ``sideways_cycles`` stays: it
  also counts the cycle edges that run down the order, which this arm does not.

* No new import cycle between one feature's own modules, at any package depth (owner 2026-12-20, "even within the
  modules there should be no tangle"; ``scripts/god_file_inner_cycles.py``, row
  ``RT-PKG-A-NEW-IMPORT-CYCLE-BETWEEN-A-FEATURES-OWN-MODULES-IS-CAUGHT``): every edge inside a strongly connected group
  of a package's modules is counted per ``package|module a|module b`` under ``inner_cycles``, exact and shrink-only.

* Every row of a lazy door names something its module has (``scripts/god_file_door_rows.py``); no baseline.

Baseline: ``tests/fixtures/import_layers_grandfathered.json``.
"""

from __future__ import annotations

import sys

import pytest

from scripts import god_file_domain_layers as domain
from scripts import god_file_probe as probe
from scripts import god_file_update_door as update_door
from tests._fork_scope import is_fork_authored

pytestmark = pytest.mark.gate


@pytest.fixture(scope="module")
def census() -> dict[str, list]:
    """One census of the live tree behind all eight arm cases (fork-hygiene
    FORK-TEST-FORK-IMPORT-LAYERS: each case re-built it, ~4.6 s apiece)."""
    return probe.layer_census()


def _arm(census: dict[str, list], key: str) -> probe.Drift:
    return probe.compare_sets(f"W0-G6 {key}", set(census[key]), probe.layer_fixture().get(key, set()))


@pytest.mark.parametrize("key", probe.LAYER_ARMS)
def test_no_new_site(census, key):
    drift = _arm(census, key)
    assert not drift.new, f"new {key} sites — declare the layer / use the public door:\n" + drift.render()


@pytest.mark.parametrize("key", probe.LAYER_ARMS)
def test_a_fixed_site_loses_its_row(census, key):
    drift = _arm(census, key)
    assert not drift.stale, "delete these rows — the site is gone:\n" + drift.render()


def test_every_single_dependency_operation_uses_its_declared_target():
    drift = probe.door_operation_drift()
    assert not drift.red, drift.render()


def test_every_name_a_lazy_door_serves_is_one_its_module_has():
    drift = probe.door_row_drift()
    assert not drift.new, "these door rows name nothing; point each at the module that has the name:\n" + drift.render()


def test_the_door_row_arm_flags_a_moved_name_and_not_a_submodule_an_alias_or_a_computed_name(tmp_path):
    """Killing mutation: skip the lookup in ``dead_rows`` and the two dead rows below pass."""
    from scripts import god_file_door_rows as door_rows

    (tmp_path / "rt" / "a").mkdir(parents=True)
    (tmp_path / "rt" / "b.py").write_text(
        "try:\n    from x import borrowed\nexcept ImportError:\n    borrowed = None\nLEFT, RIGHT = 1, 2\n"
        "def __getattr__(name):\n    if name == 'late': return 1\n    raise AttributeError(name)\n", encoding="utf-8")
    (tmp_path / "rt" / "a" / "inner.py").write_text("def work(): ...\n", encoding="utf-8")
    (tmp_path / "rt" / "a" / "__init__.py").write_text(
        "_ROWS = {'inner': 'rt.a.inner', 'work': 'rt.a.inner', 'run': 'rt.a.inner:work', 'borrowed': 'rt.b',\n"
        "         'RIGHT': 'rt.b', 'late': 'rt.b', 'moved': 'rt.b', 'gone': 'rt.deleted'}\n"
        "__getattr__ = lazy_door(__name__, _ROWS)\n", encoding="utf-8")
    dead = door_rows.dead_rows(
        tmp_path, ["rt/a/__init__.py"], lambda path: door_rows.door_facts(path, (tmp_path / path).read_text(encoding="utf-8")))
    assert dead == {"rt/a/__init__.py|moved|rt.b", "rt/a/__init__.py|gone|rt.deleted"}


def test_private_reaches_cannot_be_grandfathered_outside_the_door(census):
    for key in ("private_upstream_imports", "private_upstream_attributes"):
        outside = [row for row in census[key] if not row.startswith("agent_runtime/upstream_doors/")]
        assert not outside, outside


def test_update_door_uses_exactly_its_declared_upstream_dependencies():
    drift = probe.update_door_drift()
    assert not drift.red, drift.render()


@pytest.mark.parametrize("original,replacement", [
    ("_installed_desktop_apps", "_other_apps"),
    ("_run_pre_update_backup", "_other_backup"),
])
def test_update_door_detects_a_changed_indirect_main_hook(tmp_path, original, replacement):
    """A renamed _m() hook is both an undeclared read and a stale dependency."""
    path = tmp_path / update_door.DOOR
    path.parent.mkdir(parents=True)
    source = (probe.ROOT / update_door.DOOR).read_text(encoding="utf-8")
    path.write_text(source.replace(original, replacement), encoding="utf-8")
    drift = probe.update_door_drift(tmp_path)
    assert drift.new == [f"{update_door.DOOR}|hermes_cli.main|{replacement}"]
    assert drift.stale == [f"{update_door.DOOR}|hermes_cli.main|{original}"]


@pytest.fixture(scope="module")
def arm_sites() -> dict[str, dict[str, list[tuple[str, int]]]]:
    """The three feature-map arms' live sites, from one map read and one edge walk."""
    from scripts import god_file_feature_arms as arms

    return arms.censuses(probe.ROOT)


@pytest.fixture(scope="module")
def domain_sites(arm_sites) -> dict[str, list[tuple[str, int]]]:
    return arm_sites[domain.FIXTURE_KEY]


def _fork_written(sites: dict[str, list[tuple[str, int]]], rows: list[str]) -> list[str]:
    """The rows with an importer line the fork wrote (``tests/_fork_scope``): the walk reads the map's
    fork files only, so this keeps every row today and drops a demonstrably upstream line."""
    def key(row: str) -> str:
        return row.split(": ", 1)[0]
    return [row for row in rows if any(is_fork_authored(path, n) for path, n in sites.get(key(row), []))]


def test_upstream_doors_do_not_reach_higher_feature_facades():
    """The map declares some doors (including chats) before assigning their __init__.py to a part."""
    import ast

    from scripts import fork_feature_map as feature_map
    from scripts.god_file_scope import module_name, resolve_from

    root = probe.ROOT
    _, features, _ = feature_map.load_source((root / feature_map.SOURCE).read_text(encoding="utf-8"))
    layers = {f.id: f.layer for f in features}
    source = next(f for f in features if f.id == "upstream-doors")
    homes = {f.door: domain.Home(f.id, f.layer) for f in features if f.door.endswith(".py")}
    modules = {p.relative_to(root).as_posix() for p in (root / source.home).rglob("*.py")}
    homes.update(dict.fromkeys(modules, domain.Home(source.id, source.layer)))

    def tree_of(path):
        return ast.parse((root / path).read_text(encoding="utf-8")) if path in modules else None

    edges = domain.feature_edges(homes, tree_of, module_name, resolve_from)
    assert domain.census(edges, layers) == {}


def test_no_new_upward_domain_import(domain_sites):
    drift = probe.feature_arm_drift(domain.FIXTURE_KEY, domain_sites)
    reached = _fork_written(domain_sites, drift.new + drift.grew)
    assert not reached, (
        "new upward imports between the fork's feature layers — move the code down, publish an "
        "event or return a result; never add a row:\n" + drift.render()
    )


def test_a_removed_upward_domain_import_leaves_the_baseline(domain_sites):
    drift = probe.feature_arm_drift(domain.FIXTURE_KEY, domain_sites)
    assert not drift.stale, (
        "lower these rows in the same commit (`python scripts/god_file_probe.py --write-fixtures`):\n"
        + drift.render()
    )


def test_the_domain_arm_flags_an_upward_feature_edge_and_a_new_one_fails():
    """Positive control: a state feature's module-level and function-body imports of a domain are
    upward, its ``TYPE_CHECKING`` import is not walked, a same-layer import and a downward one are not
    upward, the §4 rule reds transport -> ``snapshot`` but not -> another read model, and a new pair
    is NEW against the baseline."""
    import ast

    homes = {
        "rt/store_rows.py": domain.Home("store", "L1"),
        "rt/config.py": domain.Home("config", "L1"),
        "rt/vocab.py": domain.Home("vocabulary", "L0"),
        "rt/chat.py": domain.Home("chats", "L2"),
        "rt/rpc.py": domain.Home("serve", "L4"),
        "rt/frame.py": domain.Home("snapshot", "L3"),
        "rt/stream.py": domain.Home("stream", "L3"),
    }
    sources = {
        "rt/store_rows.py": (
            "from typing import TYPE_CHECKING\n"
            "from rt import chat, config, vocab\n"
            "if TYPE_CHECKING:\n    from rt import rpc\n"
            "def row():\n    import rt.chat\n"
        ),
        "rt/rpc.py": "def read():\n    from . import frame\n    from .stream import hub\n",
    }
    trees = {path: ast.parse(sources.get(path, "")) for path in homes}
    edges = domain.feature_edges(homes, trees.get, probe.module_name, probe._resolve_from)
    layers = {home.feature: home.layer for home in homes.values()}
    sites = domain.census(edges, layers)
    assert sites == {
        "serve|snapshot": [("rt/rpc.py", 2)],
        "store|chats": [("rt/store_rows.py", 2), ("rt/store_rows.py", 6)],
    }
    assert set(edges) == {("store", "chats"), ("store", "config"), ("store", "vocabulary"),
                          ("serve", "snapshot"), ("serve", "stream")}
    assert domain.compare(domain.counts(sites), {"store|chats": 2}) == (["serve|snapshot"], [], [])
    assert domain.compare({"a|b": 2}, {"a|b": 3}) == ([], [], ["a|b: 3 -> 2"])
    assert domain.compare({"a|b": 3, "c|d": 1}, {"a|b": 2}) == (["c|d"], ["a|b: 2 -> 3"], [])


def test_an_import_through_a_door_in_no_part_counts_against_its_feature(tmp_path):
    """A feature's door that sits in none of its parts still owns the imports made through it: a
    vocabulary module importing the chat-tools door is upward. KILLING MUTATION: ``with_doors``
    returning ``homes`` unchanged (the import resolves to no feature and the census is empty)."""
    import ast
    from types import SimpleNamespace

    from scripts import fork_feature_map as feature_map

    (tmp_path / "rt" / "tools").mkdir(parents=True)
    (tmp_path / "rt" / "tools" / "__init__.py").write_text("", encoding="utf-8")
    features = [
        SimpleNamespace(id="chat-tools", door="rt/tools/__init__.py", layer="L2"),
        SimpleNamespace(id="vocabulary", door="rt/vocab/__init__.py", layer="L0"),
    ]
    homes = feature_map.with_doors({"rt/vocab/wait.py": domain.Home("vocabulary", "L0")}, features, tmp_path)
    trees = {"rt/vocab/wait.py": ast.parse("def ceiling():\n    from rt.tools import scope\n")}
    edges = domain.feature_edges(homes, trees.get, probe.module_name, probe._resolve_from)
    assert domain.census(edges, {"chat-tools": "L2", "vocabulary": "L0"}) == {
        "vocabulary|chat-tools": [("rt/vocab/wait.py", 2)],
    }


def test_the_attribute_arm_sees_an_alias_a_package_member_and_a_class_but_not_a_fork_module():
    """Positive control for ``private_upstream_attributes`` (fork-hygiene M1.05/M1.07)."""
    import ast

    source = (
        "import tools.skills_tool as st\n"
        "from hermes_cli import auth\n"
        "from persistence_assembly import Persistence\n"
        "import agent_runtime.agents.identity.persona_assignments as fork_mod\n"
        "st._find_all_skills\n"
        "auth._auth_file_path()\n"
        "Persistence._bound_store = None\n"
        "st.__name__\n"
        "fork_mod._private\n"
    )
    rows = probe.private_upstream_attributes(probe.ROOT, probe.upstream_paths(), "x/fork.py", ast.parse(source))
    assert rows == {
        "x/fork.py|tools.skills_tool|_find_all_skills",
        "x/fork.py|hermes_cli.auth|_auth_file_path",
        "x/fork.py|persistence_assembly.Persistence|_bound_store",
    }


def _missing_dependency(missing: dict[str, str]) -> str:
    """Name the environment defect: which declared module, which missing import, which extra."""
    import tomllib

    pyproject = tomllib.loads((probe.ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    extras = pyproject.get("project", {}).get("optional-dependencies", {})
    lines = ["the test venv cannot import these declared modules — a missing DEPENDENCY, not a layer defect:"]
    for module, name in sorted(missing.items()):
        top = (name or "").split(".")[0]
        fix = f"the `{top}` extra: re-sync with `pip install -e .[{top}]`" if top in extras else "no extra of that name"
        lines.append(f"  {module}: No module named {name!r} ({fix})")
    return "\n".join(lines)


def test_declared_layers_are_bound_at_runtime_and_point_down():
    """Waits for nothing but the processor: it loads every fork module once (4 s alone), and a red at the time limit says
    that the computer was full, not that an import points up."""

    root = probe.ROOT
    declared = probe.declared_modules(root)
    layers, missing = {}, {}
    for path, dotted in declared.items():
        try:
            layers[dotted] = probe.runtime_layer(root, path)
        except ModuleNotFoundError as exc:
            missing[dotted] = exc.name or str(exc)
    unbound = sorted(m for m, layer in layers.items() if layer is None)
    assert not unbound, f"these modules spell a layer the runtime does not bind: {unbound}"
    imports = {dotted: probe.module_imports(root, path) for path, dotted in declared.items()}
    assert probe.layer_violations(layers, imports) == []
    assert not missing, _missing_dependency(missing)


def test_the_layer_check_reds_an_upward_import_read_at_runtime(tmp_path, monkeypatch):
    """Positive control: a real package, layers read by importing it, one upward import."""
    package = tmp_path / "w0g6pkg"
    package.mkdir()
    (package / "__init__.py").write_text('__layers__ = {"wire": "wiring"}\n', encoding="utf-8")
    (package / "store.py").write_text(
        '_LAYER = "stores"\n__layer__ = _LAYER\nfrom w0g6pkg import wire\n', encoding="utf-8"
    )
    (package / "wire.py").write_text("VALUE = 1\n", encoding="utf-8")
    (package / "model.py").write_text('__layer__ = "models"\n', encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        paths = {"w0g6pkg/store.py", "w0g6pkg/wire.py", "w0g6pkg/model.py"}
        assert all(probe.declares_layer(tmp_path, p) for p in paths)
        layers = {probe.module_name(p): probe.runtime_layer(tmp_path, p) for p in paths}
        assert layers == {"w0g6pkg.store": "stores", "w0g6pkg.wire": "wiring", "w0g6pkg.model": "models"}
        imports = {probe.module_name(p): probe.module_imports(tmp_path, p) for p in paths}
        assert probe.layer_violations(layers, imports) == [
            "w0g6pkg.store (stores) imports w0g6pkg.wire (wiring) — an upward import"
        ]
        assert probe.layer_violations({**layers, "w0g6pkg.store": "lanes"}, imports) == [
            "w0g6pkg.store (lanes) imports w0g6pkg.wire (wiring) — an upward import"
        ]
        assert probe.layer_violations({**layers, "w0g6pkg.store": "wiring"}, imports) == []
    finally:
        for name in [m for m in sys.modules if m.startswith("w0g6pkg")]:
            del sys.modules[name]


def test_a_package_door_name_is_keyed_to_the_submodule_that_defines_it(tmp_path, monkeypatch):
    """A door declared at the package's top layer re-exports a lower fact: a lower consumer of
    that fact is no upward edge, a consumer of the door's higher fact still is, and a name the
    ``__init__`` defines itself stays keyed to the door (the conservative key)."""
    package = tmp_path / "w0g6door"
    package.mkdir()
    sources = {
        "__init__": ['__layer__ = "lanes"', "from .vocab import NAME", "from .lane import RUN", "OWN = 1"],
        "vocab": ['__layer__ = "models"', 'NAME = "n"'],
        "lane": ['__layer__ = "lanes"', "RUN = 1"],
        "uses_name": ['__layer__ = "models"', "from w0g6door import NAME"],
        "uses_run": ['__layer__ = "models"', "from w0g6door import RUN"],
        "uses_own": ['__layer__ = "models"', "from w0g6door import OWN"],
    }
    for name, lines in sources.items():
        (package / f"{name}.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        paths = [f"w0g6door/{name}.py" for name in sources]
        layers = {probe.module_name(p): probe.runtime_layer(tmp_path, p) for p in paths}
        imports = {probe.module_name(p): probe.module_imports(tmp_path, p) for p in paths}
        assert imports["w0g6door.uses_name"] == ["w0g6door.vocab.NAME"]
        assert probe.layer_violations(layers, imports) == [
            "w0g6door.uses_own (models) imports w0g6door (lanes) — an upward import",
            "w0g6door.uses_run (models) imports w0g6door.lane (lanes) — an upward import",
        ]
    finally:
        for name in [m for m in sys.modules if m.startswith("w0g6door")]:
            del sys.modules[name]


def test_facade_constant_and_similarly_named_module_have_distinct_layers(tmp_path, monkeypatch):
    """Exercise a case-insensitive lookup on every OS, with real files and the real door resolver."""
    from scripts import god_file_scope as scope

    package = tmp_path / "routes"
    package.mkdir()
    (package / "__init__.py").write_text(
        '_LAZY_EXPORTS = {"MODEL_ROUTE": "routes.model_route"}\n', encoding="utf-8",
    )
    (package / "model_route.py").write_text('MODEL_ROUTE = "model_route"\n', encoding="utf-8")
    (tmp_path / "consumer.py").write_text("from routes import MODEL_ROUTE\n", encoding="utf-8")
    from pathlib import Path

    real_is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: path.name == "MODEL_ROUTE.py" or real_is_file(path))
    assert scope.module_path(tmp_path, "routes.model_route") == "routes/model_route.py"
    assert scope.module_path(tmp_path, "routes.MODEL_ROUTE") is None
    assert probe.module_imports(tmp_path, "consumer.py") == ["routes.model_route.MODEL_ROUTE"]
    layers = {"consumer": "policy", "routes": "lanes", "routes.model_route": "stores"}
    assert probe.layer_violations(layers, {"consumer": probe.module_imports(tmp_path, "consumer.py")}) == [
        "consumer (policy) imports routes.model_route (stores) — an upward import"
    ]


def test_a_lazy_door_name_is_keyed_to_the_submodule_its_table_names(tmp_path, monkeypatch):
    """A PEP 562 door (``_LAZY_EXPORTS``, as ``agent_runtime/providers/``) keys each name to the
    module its table names, ``module:attr`` included: a lower consumer of a lower fact through
    the door is no upward edge; a consumer of its higher fact still is."""
    package = tmp_path / "w0g6lazy"
    package.mkdir()
    sources = {
        "__init__": ['__layer__ = "lanes"',
                     '_LAZY_EXPORTS: dict[str, str] = {"NAME": "w0g6lazy.vocab", "RUN_IT": "w0g6lazy.lane:RUN"}',
                     "import importlib", "def __getattr__(name):",
                     "    module, _, attr = _LAZY_EXPORTS[name].partition(':')",
                     "    return getattr(importlib.import_module(module), attr or name)"],
        "vocab": ['__layer__ = "models"', 'NAME = "n"'],
        "lane": ['__layer__ = "lanes"', "RUN = 1"],
        "uses_name": ['__layer__ = "models"', "from w0g6lazy import NAME"],
        "uses_run": ['__layer__ = "models"', "from w0g6lazy import RUN_IT"],
    }
    for name, lines in sources.items():
        (package / f"{name}.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        paths = [f"w0g6lazy/{name}.py" for name in sources]
        layers = {probe.module_name(p): probe.runtime_layer(tmp_path, p) for p in paths}
        imports = {probe.module_name(p): probe.module_imports(tmp_path, p) for p in paths}
        # MUTATION: return None from god_file_scope._lazy_export_target and uses_name keys to the
        # lanes door, an upward edge, so this reddens.
        assert probe.layer_violations(layers, imports) == [
            "w0g6lazy.uses_run (models) imports w0g6lazy.lane (lanes) — an upward import",
        ]
    finally:
        for name in [m for m in sys.modules if m.startswith("w0g6lazy")]:
            del sys.modules[name]


def test_a_fork_submodule_under_an_upstream_package_is_not_a_private_name(tmp_path):
    """Positive control both ways: ``from pkg import _mod`` of a real FILE is a
    module import; ``from pkg import _name`` of a name is the private reach."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("_name = 1", encoding="utf-8")
    (tmp_path / "pkg" / "_mod.py").write_text("", encoding="utf-8")
    upstream = frozenset({"pkg/__init__.py"})
    assert probe.is_private_upstream_import(tmp_path, upstream, "pkg", "_name")
    assert not probe.is_private_upstream_import(tmp_path, upstream, "pkg", "_mod")
    assert not probe.is_private_upstream_import(tmp_path, upstream, "pkg", "public")
    assert not probe.is_private_upstream_import(tmp_path, upstream, "forkpkg", "_name")


def test_fork_only_trees_are_discovered_not_listed(tmp_path):
    """Positive control both ways: a directory with no upstream file is walked; one
    sharing a directory with upstream is not, and a tracked tree finds the fork-only one
    (the live tree has none left under tools/ since running-work's dispatch moved into
    agent_runtime/, so the walk is shown on a throwaway git tree)."""
    import subprocess

    upstream = frozenset({"tools/registry.py", "agent/pet/generate/core.py"})
    assert probe.fork_only_tree("tools/fork_only_pkg/outcome.py", upstream) == "tools/fork_only_pkg/"
    assert probe.fork_only_tree("agent/fork_only_pkg/sub/x.py", upstream) == "agent/fork_only_pkg/"
    assert probe.fork_only_tree("tools/agent_chat_tool.py", upstream) is None
    assert probe.fork_only_tree("agent/pet/generate/fork_only.py", upstream) is None
    for path in ("tools/registry.py", "tools/fork_only_pkg/__init__.py", "tools/fork_only_pkg/outcome.py"):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text("", encoding="utf-8")
    manifest = tmp_path / "upstream_manifest.txt"
    manifest.write_text("tools/registry.py\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "tools"], cwd=tmp_path, check=True)
    roots = probe.layered_roots(tmp_path, manifest)
    assert set(roots) - set(probe.LAYERED_ROOTS) == {"tools/fork_only_pkg/"}


def test_packages_under_scripts_and_downstream_are_walked_and_flat_files_are_not():
    """Q31 (lane B5): a PACKAGE under ``scripts/`` or ``tests/_downstream/`` is a layered
    root — its modules must declare a layer — while a flat script or conftest there is not
    walked. Positive control both ways, from the live tree: the three packages lane B5
    created are found, and the flat gate entry beside them is not under any root."""
    roots = set(probe.layered_roots())
    assert {
        "scripts/mutation_check/",
        "tests/_downstream/id_markers/",
        "tests/_downstream/hermes_cli_conftest/",
    } <= roots
    flat = ("scripts/changed_line_mutation_check.py", "tests/_downstream/conftest_plugin.py")
    assert not [path for path in flat if path.startswith(tuple(roots))]


RETIRED = ("hermes_state", "hermes_state_registry", "model_tools", "toolsets")


def _retired_uses(name: str, source: str) -> list[tuple[str, int]]:
    """``(module, line)`` for every import of a retired module in the file, by statement or by name."""
    import ast

    uses = []
    for node in ast.walk(ast.parse(source, filename=name)):
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and not node.level:
            targets = [node.module or ""]
        elif (isinstance(node, ast.Call) and node.args
              and getattr(node.func, "id", getattr(node.func, "attr", "")) in {"import_module", "__import__"}
              and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            targets = [node.args[0].value]
        else:
            continue
        uses += [(target, node.lineno) for target in targets if target.partition(".")[0] in RETIRED]
    return uses


def test_fork_uses_current_storage_and_tool_modules():
    """No fork code, including tests, may depend on upstream's temporary forwarders."""
    import subprocess

    from scripts.kept_facts import Kept, shared_folder

    assert _retired_uses("x.py", "import toolsets as t\nfrom model_tools import f\nimport_module('hermes_state.db')\n"
                         "from . import toolsets\n") == [("toolsets", 1), ("model_tools", 2), ("hermes_state.db", 3)]
    # git reads the 17,000 files side by side; one after another on a busy disk they took over 30 s.
    named = [word for module in RETIRED for word in ("-e", module)]
    names = subprocess.run(["git", "grep", "-lzF", "--untracked", *named, "--", "*.py"], cwd=probe.ROOT, capture_output=True)
    assert names.returncode == 0, names.stderr.decode()  # this file names them itself, so there is always one
    uses = Kept(shared_folder(probe.ROOT), "retired-modules", _retired_uses, [__file__])
    violations = []
    for name in filter(None, names.stdout.decode().split("\0")):
        source = (probe.ROOT / name).read_bytes()
        violations += [f"{name} imports {target}" for target, line in uses(name, source.decode("utf-8-sig"))
                       if is_fork_authored(name, line)]
    uses.save()
    assert not violations, "\n".join(violations)


@pytest.fixture(scope="module")
def door_only_sites(arm_sites) -> dict[str, list[tuple[str, int]]]:
    return arm_sites["door_only"]


def test_no_new_reach_past_another_features_door(door_only_sites):
    drift = probe.feature_arm_drift("door_only", door_only_sites)
    reached = _fork_written(door_only_sites, drift.new + drift.grew)
    assert not reached, (
        "new imports of another feature's inner module — import its door (widen its __all__ on purpose); "
        "never add a row:\n" + drift.render()
    )


def test_a_removed_reach_past_a_door_leaves_the_baseline(door_only_sites):
    drift = probe.feature_arm_drift("door_only", door_only_sites)
    assert not drift.stale, (
        "lower these rows in the same commit (`python scripts/god_file_probe.py --write-fixtures`):\n"
        + drift.render()
    )


def test_the_door_only_arm_counts_an_inner_reach_and_not_a_door():
    """Positive control: a chat file importing the agents door, a module the agents door publishes, its own
    module and a published plugin door is clean; importing an agents inner module, at module level or in a function body, counts once per site
    against ``chats|agents``; a ``TYPE_CHECKING`` import is not walked; and a new pair is NEW."""
    import ast

    from scripts import god_file_door_only as door_only
    from scripts.god_file_scope import module_name, resolve_from

    homes = {
        "rt/agents/__init__.py": domain.Home("agents", "L2"),
        "rt/agents/store.py": domain.Home("agents", "L2"),
        "rt/agents/roster.py": domain.Home("agents", "L2"),
        "rt/chats/__init__.py": domain.Home("chats", "L2"),
        "rt/chats/open.py": domain.Home("chats", "L2"),
        "rt/chats/list.py": domain.Home("chats", "L2"),
        "rt/plugin_doors/harness.py": domain.Home("plugin-doors", "L5"),
    }
    sources = {
        "rt/chats/open.py": (
            "from typing import TYPE_CHECKING\n"
            "from rt.agents import PersonaStore\n"
            "from rt.chats import list\n"
            "from rt.plugin_doors import harness\n"
            "from rt.agents.store import write\n"
            "from rt.agents import roster\n"
            "if TYPE_CHECKING:\n"
            "    from rt.agents.store import Row\n"
            "def late():\n"
            "    from rt.agents import store\n"
        ),
    }

    def tree_of(path):
        return ast.parse(sources[path]) if path in sources else None

    doors = door_only.door_files({"agents": "rt/agents/__init__.py", "chats": "rt/chats/__init__.py"},
                                 {"rt/plugin_doors/harness.py"})
    published = {"rt.agents": frozenset({"PersonaStore", "roster"})}
    reaches = door_only.inner_reaches(homes, doors, domain.imports_in(tree_of, resolve_from), module_name, published)
    assert reaches == {"chats|agents": [("rt/chats/open.py", 5), ("rt/chats/open.py", 10)]}
    assert domain.compare(domain.counts(reaches), {}) == (["chats|agents"], [], [])
    assert domain.compare(domain.counts(reaches), {"chats|agents": 2}) == ([], [], [])


@pytest.fixture(scope="module")
def sideways_sites(arm_sites) -> dict[str, list[tuple[str, int]]]:
    return arm_sites["sideways_cycles"]


def test_no_new_sideways_edge_closes_or_widens_a_feature_cycle(sideways_sites):
    drift = probe.feature_arm_drift("sideways_cycles", sideways_sites)
    reached = _fork_written(sideways_sites, drift.new + drift.grew)
    assert not reached, (
        "new imports between two features of one layer that close or widen a cycle between them — move the code "
        "down, hand the value in or return a result; never add a row:\n" + drift.render()
    )


def test_a_broken_sideways_cycle_edge_leaves_the_baseline(sideways_sites):
    drift = probe.feature_arm_drift("sideways_cycles", sideways_sites)
    assert not drift.stale, (
        "lower these rows in the same commit (`python scripts/god_file_probe.py --write-fixtures`):\n"
        + drift.render()
    )


def test_the_sideways_arm_counts_a_same_layer_cycle_and_a_new_one_fails():
    """Positive control: two state features importing one another (module level and function body) are a cycle and
    both edges count, a ``TYPE_CHECKING`` import closes none, a one-way same-layer edge is no cycle, an upward edge
    inside a cycle is the domain arm's, not this one's, and a planted mutual edge is NEW against the baseline."""
    import ast

    from scripts import god_file_sideways_cycles as sideways

    homes = {
        "rt/roots.py": domain.Home("install-roots", "L1"),
        "rt/store.py": domain.Home("store", "L1"),
        "rt/config.py": domain.Home("config", "L1"),
        "rt/vocab.py": domain.Home("vocabulary", "L0"),
        "rt/chat.py": domain.Home("chats", "L2"),
    }
    sources = {
        "rt/roots.py": "from rt import vocab\ndef read():\n    from rt import store\n",
        "rt/store.py": (
            "from typing import TYPE_CHECKING\nfrom rt import roots, config, chat\n"
            "if TYPE_CHECKING:\n    from rt import vocab\n"
        ),
        "rt/config.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from rt import store\n",
        "rt/chat.py": "from rt import store\n",
        "rt/vocab.py": "",
    }
    layers = {home.feature: home.layer for home in homes.values()}

    def sites_of(sources):
        trees = {path: ast.parse(sources.get(path, "")) for path in homes}
        return sideways.census(domain.feature_edges(homes, trees.get, probe.module_name, probe._resolve_from), layers)

    sites = sites_of(sources)
    assert sites == {"install-roots|store": [("rt/roots.py", 3)], "store|install-roots": [("rt/store.py", 2)]}
    assert domain.compare(domain.counts(sites), {}) == (["install-roots|store", "store|install-roots"], [], [])
    planted = sites_of({**sources, "rt/config.py": "from rt import store\n"})
    assert domain.compare(domain.counts(planted), domain.counts(sites)) == (["config|store", "store|config"], [], [])
    broken = sites_of({**sources, "rt/roots.py": "from rt import vocab\n"})
    assert domain.compare(domain.counts(broken), domain.counts(sites)) == (
        [], [], ["install-roots|store: 1 -> 0", "store|install-roots: 1 -> 0"])


@pytest.fixture(scope="module")
def order_sites(arm_sites) -> dict[str, list[tuple[str, int]]]:
    return arm_sites["against_order"]


def test_no_new_import_runs_against_the_written_feature_order(order_sites):
    drift = probe.feature_arm_drift("against_order", order_sites)
    reached = _fork_written(order_sites, drift.new + drift.grew)
    assert not reached, (
        "new imports from a feature into one the written order (`order:` in fork-features.yaml) ranks above it — "
        "move the code down, hand the value in or publish an event; never add a row or reorder to fit:\n"
        + drift.render()
    )


def test_a_removed_against_order_import_leaves_the_baseline(order_sites):
    drift = probe.feature_arm_drift("against_order", order_sites)
    assert not drift.stale, (
        "lower these rows in the same commit (`python scripts/god_file_probe.py --write-fixtures`):\n"
        + drift.render()
    )


def test_the_order_arm_counts_an_edge_up_the_order_and_a_new_one_fails():
    """Positive control: with the order store < config < chats, an import up the order counts (same layer or upward,
    module level or function body), one down it does not, a ``TYPE_CHECKING`` import is none, a planted edge up the
    order is NEW and a removed one STALE. Killing mutations: drop the rank comparison, or flip it to ``<``, in
    ``god_file_feature_order.against``."""
    import ast

    from scripts import god_file_feature_order as order_arm

    homes = {"rt/store.py": domain.Home("store", "L1"), "rt/config.py": domain.Home("config", "L1"),
             "rt/chat.py": domain.Home("chats", "L2")}
    sources = {
        "rt/store.py": "def read():\n    from rt import config\n",
        "rt/config.py": (
            "from typing import TYPE_CHECKING\nfrom rt import store\nif TYPE_CHECKING:\n    from rt import chat\n"
        ),
        "rt/chat.py": "from rt import store, config\n",
    }
    order = ["store", "config", "chats"]

    def sites_of(sources):
        trees = {path: ast.parse(sources.get(path, "")) for path in homes}
        edges = domain.feature_edges(homes, trees.get, probe.module_name, probe._resolve_from)
        return order_arm.census(edges, order)

    sites = sites_of(sources)
    assert sites == {"store|config": [("rt/store.py", 2)]}
    planted = sites_of({**sources, "rt/config.py": "from rt import store\ndef late():\n    from rt import chat\n"})
    assert domain.compare(domain.counts(planted), domain.counts(sites)) == (["config|chats"], [], [])
    broken = sites_of({**sources, "rt/store.py": ""})
    assert domain.compare(domain.counts(broken), domain.counts(sites)) == ([], [], ["store|config: 1 -> 0"])


@pytest.fixture(scope="module")
def inner_sites(arm_sites) -> dict[str, list[tuple[str, int]]]:
    return arm_sites["inner_cycles"]


def test_no_new_import_cycle_between_a_features_own_modules(inner_sites):
    drift = probe.feature_arm_drift("inner_cycles", inner_sites)
    reached = _fork_written(inner_sites, drift.new + drift.grew)
    assert not reached, (
        "new imports that close or widen a cycle between one feature's own modules — make the inner graph one way "
        "(move the shared piece down into its own module behind a clean door); never add a row:\n" + drift.render()
    )


def test_a_broken_inner_cycle_edge_leaves_the_baseline(inner_sites):
    drift = probe.feature_arm_drift("inner_cycles", inner_sites)
    assert not drift.stale, (
        "lower these rows in the same commit (`python scripts/god_file_probe.py --write-fixtures`):\n"
        + drift.render()
    )


def test_the_inner_arm_counts_a_cycle_through_its_own_door():
    """Positive control: inside one package, a late import of a name through the package's own lazy door resolves to
    the module owning it and closes a cycle with that module's import back; a sub-package is one module behind its
    door; a one-way edge, a ``TYPE_CHECKING`` import and an edge to another feature's file count none; a planted
    mutual import is NEW and a removed one STALE. Killing mutations: skip the door resolution, or count an edge with
    one end in a group, in ``god_file_inner_cycles``."""
    import ast

    from scripts import god_file_inner_cycles as inner

    sources = {
        "pkg/__init__.py": "from .a import a_fn\n_LAZY_EXPORTS = {\n    'b_fn': 'pkg.b',\n}\n",
        "pkg/a.py": "from pkg import e\ndef a_fn():\n    from pkg import b_fn\n",
        "pkg/b.py": "from pkg.a import a_fn\ndef b_fn():\n    pass\n",
        "pkg/c.py": "from pkg import a_fn\nfrom pkg import d\ndef f():\n    from pkg.sub import x\n",
        "pkg/d.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from pkg import c\n",
        "pkg/e.py": "from pkg import a\n",
        "pkg/sub/__init__.py": "",
        "pkg/sub/x.py": "from pkg import c\n",
    }
    homes = {path: domain.Home("other" if path == "pkg/e.py" else "feat", "L2") for path in sources}
    lazy = {"pkg": {"b_fn": "pkg.b"}}

    def sites_of(sources):
        trees = {path: ast.parse(sources[path]) for path in homes}
        scopes = inner.packages(homes, sources.__contains__)
        return inner.census(homes, scopes, domain.imports_in(trees.get, probe._resolve_from), trees.get,
                            probe.module_name, probe._resolve_from, lazy)

    sites = sites_of(sources)
    assert sites == {
        "pkg|a.py|b.py": [("pkg/a.py", 3)], "pkg|b.py|a.py": [("pkg/b.py", 1)],
        "pkg|c.py|sub/": [("pkg/c.py", 4)], "pkg|sub/|c.py": [("pkg/sub/x.py", 1)],
    }
    planted = sites_of({**sources, "pkg/d.py": "from pkg import c\n"})
    assert domain.compare(domain.counts(planted), domain.counts(sites)) == (["pkg|c.py|d.py", "pkg|d.py|c.py"], [], [])
    broken = sites_of({**sources, "pkg/b.py": "def b_fn():\n    pass\n"})
    assert domain.compare(domain.counts(broken), domain.counts(sites)) == (
        [], [], ["pkg|a.py|b.py: 1 -> 0", "pkg|b.py|a.py: 1 -> 0"])
