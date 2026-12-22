"""What a bundle leaves out although something it ships names it: every case is judged in the profile.

The import walk (``scripts/bundle_profile_closure.py``) proves what shipped code loads at module level.
Three kinds of name escape it, and each once left a player's tool dead in the bundle while every build
passed (the owner of a chat, 2026-12-22):

* a lazy, unguarded import inside a module the profile forces in: only its module-level imports ship
  with it (``terminal_backends.spawn`` -> ``sudo_password_note``: no command ran);
* a module named by a string in a table or a forwarder that some shipped module imports from
  (``pm.registry`` -> ``pm.security_packages``: no file search; ``agent.lazy_forward``);
* a plugin folder the core looks up by name (``plugins/delegation``: no helper could start).

:func:`absence_problems` lists each such absence that the profile neither ships (``packaging.roots``,
``packaging.forced_modules``, ``packaging.plugins``) nor names with its reason under
``packaging.left_out``. A new upstream module, table entry or plugin folder is therefore a refused build
until a person has judged it, never a tool that fails on a player's machine.
"""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.bundle_profile_closure import _imports, facade_exports, resolve_owner

_IMPORT_CALLS = frozenset({"import_module", "__import__"})


def lazy_absences(shipped: set[str], index: dict[str, Path], *, switched_off=()) -> dict[str, str]:
    """Unshipped module -> one shipped line importing it lazily and unguarded: an ImportError when it runs."""
    facades = facade_exports()
    out: dict[str, str] = {}
    for module in sorted(shipped & index.keys()):
        path = index[module]
        for dotted, eager, guarded, line in _imports(path, module, path.name == "__init__.py", switched_off=switched_off):
            owner = resolve_owner(dotted, index, facades)
            if not eager and not guarded and owner is not None and owner not in shipped:
                out.setdefault(owner, f"{module}:{line}")
    return out


def _imports_by_name(tree: ast.AST) -> bool:
    """Does the module import from a name it computes (a table, a forwarder's argument)?"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args and not isinstance(node.args[0], ast.Constant):
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            if name in _IMPORT_CALLS:
                return True
    return False


def _takes_module_names(source: str) -> bool:
    """A cheap look before the parse: the calls above, or the shared forwarders of ``agent.lazy_forward``."""
    return "import_module" in source or "__import__" in source or "lazy_forward" in source


def named_absences(shipped: set[str], index: dict[str, Path]) -> dict[str, str]:
    """Unshipped module -> one line naming it as a string, in a shipped module that imports from computed names."""
    out: dict[str, str] = {}
    for module in sorted(shipped & index.keys()):
        source = index[module].read_text(encoding="utf-8-sig")
        if not _takes_module_names(source):
            continue
        tree = ast.parse(source)
        # MUTATION: skip this branch's ``lazy_forward`` half and the forwarder case of test_bundle_judged_absences reddens.
        if "lazy_forward" not in source and not _imports_by_name(tree):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                name = node.value.split(":")[0]
                if "." in name and name in index and name not in shipped:
                    out.setdefault(name, f"{module}:{node.lineno}")
    return out


def plugin_folders(tracked: list[str]) -> set[str]:
    """Every tracked plugin folder: ``plugins/<dir>/...`` with a file in it."""
    return {rel.split("/")[1] for rel in tracked if rel.startswith("plugins/") and rel.count("/") >= 2}


def _switched_off(name: str, manifest) -> bool:
    return any(name == off or name.startswith(off + ".") for off in manifest.switched_off_modules)


def absence_problems(manifest, shipped: set[str], index: dict[str, Path], tracked: list[str]) -> list[str]:
    """Every absence the profile does not judge, and every judgement that no longer says anything true.

    A profile with a sibling tree (the phone) answers to its own counted list instead
    (``scripts/bundle_profile_gate.py::lazy_into_unshipped``)."""
    if manifest.packaging_forced_sibling_tree:
        return []
    judged = manifest.packaging_left_out
    problems = []
    off = tuple(sorted(manifest.switched_off_modules))  # the walk's own spelling: its parses are reused
    for name, where in sorted(lazy_absences(shipped, index, switched_off=off).items()):
        if name not in judged:
            problems.append(f"unjudged absence: {where} imports {name}, which the bundle leaves out "
                            "(packaging.forced_modules ships it; packaging.left_out says why not)")
    for name, where in sorted(named_absences(shipped, index).items()):
        # A name in a table is no import that must succeed: a switched-off module is judged by its switch.
        if name not in judged and not _switched_off(name, manifest):
            problems.append(f"unjudged absence: {where} names {name}, which the bundle leaves out "
                            "(packaging.roots ships it; packaging.left_out says why not)")
    folders = plugin_folders(tracked)
    for folder in sorted(folders - set(manifest.packaging_plugins)):
        if f"plugins/{folder}" not in judged:
            problems.append(f"unjudged absence: the plugin folder plugins/{folder} is left out "
                            "(packaging.plugins ships it; packaging.left_out says why not)")
    asked = {*manifest.packaging_roots, *manifest.packaging_forced_modules,
             *(f"plugins/{name}" for name in manifest.packaging_plugins)}
    for name in sorted(judged):
        # Not "it ships": a module may ship on one target and be left out on another.
        if name in asked:
            problems.append(f"packaging.left_out names {name}, which the profile ships by name")
        elif name.removeprefix("plugins/") not in folders if "/" in name else name not in index:
            problems.append(f"stale packaging.left_out entry: {name} is not in the tree")
    return problems
