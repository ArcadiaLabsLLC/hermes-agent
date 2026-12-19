"""W0-G6's door-only arm: fork code in one feature reaches another feature only through that feature's door.

Row ``RT-PKG-FORK-CODE-REACHES-ANOTHER-FEATURE-ONLY-THROUGH-ITS-DOOR`` (task
``TASK-HERMES-RUNTIME-IN-LAYERED-PACKAGES``); the rule is the fork extraction runbook's "Other features reach only
facades too": a fork file of feature A that imports a module of feature B imports B's door (``door:`` in
``docs/agent-runtime-harness/reference/fork-features.yaml``), never one of B's inner modules. The walk is the
domain arm's (``god_file_domain_layers.run_imports``: module-level and function-body imports, ``TYPE_CHECKING``
left out), and a target is the file of the deepest module the import names, so ``from pkg import mod`` reaching a
module of ``pkg`` counts as reaching that module.

What counts as a door: each feature's ``door`` file, plus, for the ``plugin-doors`` feature ("one door per fork
plugin"), every module the fork's published plugin surface lists (``hermes_cli/data/plugin_api_fork.json``). A name a
door publishes in its ``__all__`` is reached through the door even when it is one of the feature's modules
(``from agent_runtime.install_roots import roots``: the door's lazy table hands the module out on purpose).

The baseline is a count per ``importer feature|target feature`` in ``tests/fixtures/import_layers_grandfathered.json``
under ``door_only``, EXACT and shrink-only as the domain arm's is (``god_file_domain_layers.compare``): a new pair is
NEW, a higher count GREW, a lower count STALE until the same commit lowers its row
(``python scripts/god_file_probe.py --write-fixtures``).
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Callable, Iterable, Mapping

try:  # imported as ``scripts.god_file_door_only`` (the gates)
    from scripts.god_file_domain_layers import Home, Site, _file_of_deepest_module, run_imports
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    from god_file_domain_layers import Home, Site, _file_of_deepest_module, run_imports

#: The fixture key this arm's baseline lives under.
FIXTURE_KEY = "door_only"
#: The feature whose published plugin surface lists its doors, and where that list lives.
PLUGIN_DOORS_FEATURE = "plugin-doors"
PLUGIN_API_FORK = "hermes_cli/data/plugin_api_fork.json"


def published_plugin_doors(root: Path) -> set[str]:
    """The module files the fork's published plugin surface lists (each a ``plugin-doors`` door)."""

    path = root / PLUGIN_API_FORK
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = [entry for group in data.get("groups", []) for entry in group.get("entries", [])]
    return {entry.replace(".", "/") + ".py" for entry in entries}


def door_files(doors: Mapping[str, str], extra: Iterable[str] = ()) -> frozenset[str]:
    """Every file that is a door: each feature's ``door`` and the ``extra`` doors."""

    return frozenset({*doors.values(), *extra})


def published_names(door_modules: Iterable[str]) -> dict[str, frozenset[str]]:
    """Each door module's published names (its ``__all__``, read at runtime: a lazy door costs nothing to ask)."""

    import importlib

    out: dict[str, frozenset[str]] = {}
    for dotted in door_modules:
        try:
            out[dotted] = frozenset(getattr(importlib.import_module(dotted), "__all__", ()) or ())
        except Exception:  # a door that cannot be imported here publishes nothing the walk can trust
            out[dotted] = frozenset()
    return out


def _through_a_door(dotted: str, published: Mapping[str, frozenset[str]]) -> bool:
    parent, _, name = dotted.rpartition(".")
    return name in published.get(parent, ())


def inner_reaches(
    homes: Mapping[str, Home], doors: frozenset[str], tree_of: Callable[[str], ast.Module | None], module_name, resolve,
    published: Mapping[str, frozenset[str]] | None = None,
) -> dict[str, list[Site]]:
    """``{"importer feature|target feature": [sites]}`` for every import of another feature's file that is not one of
    its doors, nor a name one of its doors publishes (``published``: door module -> its ``__all__``)."""

    index = {module_name(p): p for p in homes if p.endswith(".py")}
    out: dict[str, list[Site]] = {}
    for path in sorted(index.values()):
        tree = tree_of(path)
        if tree is None:
            continue
        source = homes[path].feature
        for dotted, line in run_imports(path, tree, resolve):
            target = _file_of_deepest_module(dotted, index)
            # MUTATION: drop ``or target in doors`` and test_the_door_only_arm_counts_an_inner_reach_and_not_a_door
            # reddens (the door import is counted).
            if target is None or homes[target].feature == source or target in doors:
                continue
            # MUTATION: drop this check and test_the_door_only_arm_counts_an_inner_reach_and_not_a_door reddens
            # (a module the door publishes is counted).
            if _through_a_door(dotted, published or {}):
                continue
            out.setdefault(f"{source}|{homes[target].feature}", []).append((path, line))
    return {key: sorted(sites) for key, sites in sorted(out.items())}
