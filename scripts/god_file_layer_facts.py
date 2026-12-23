"""What the W0-G6 layer census asks of one file, from its text alone (kept by content, ``scripts/kept_facts.py``):
its imports, the ``alias._private`` reaches it spells, and the layer it declares or, for a package, maps."""

from __future__ import annotations

import ast
import warnings
from pathlib import Path

try:
    from scripts import god_file_scope as _scope
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    import god_file_scope as _scope

READERS = (__file__, Path(__file__).with_name("god_file_scope.py"))


def _top_assignment(tree: ast.Module, name: str) -> ast.expr | None:
    """The value a module binds to ``name`` at top level, or None when it binds nothing."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return value
    return None


def layer_facts(path: str, source: str) -> dict | None:
    """The file's facts; None when it does not parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError):
        return None
    table = _top_assignment(tree, "__layers__")
    return {
        "declares": _top_assignment(tree, "__layer__") is not None,
        # Submodule stems a package ``__init__`` lists in a literal ``__layers__`` dict.
        "maps": [k.value for k in table.keys if _scope.is_str(k)] if isinstance(table, ast.Dict) else [],
        "imports": list(_scope.imports_of(path, tree)),
        "reaches": _scope.private_reaches(path, tree),
    }
