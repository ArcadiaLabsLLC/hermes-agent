"""What the fork feature map and the feature arms read out of one source file, kept by its content.

The imports that can run, the string literals that name a module, and the methods it registers
(``scripts/kept_facts.py`` says how long an answer holds).
"""

from __future__ import annotations

import ast
import re
import warnings
from pathlib import Path
from typing import NamedTuple

from scripts.god_file_domain_layers import run_imports
from scripts.god_file_scope import resolve_from
from scripts.kept_facts import Kept, shared_folder

DOTTED = re.compile(r"^[A-Za-z_][\w]*(?:\.[A-Za-z_][\w-]*)+(?::[\w.]+)?$")


class Facts(NamedTuple):
    imports: list[tuple[str, int]]  # (dotted target, line), TYPE_CHECKING left out
    literals: list[str]  # module names spelled in strings
    methods: list[str]  # names registered with ``@method("...")``


def read_facts(path: str, source: str) -> Facts | None:
    """The file's facts, or None when it does not parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            module = ast.parse(source, filename=path)
    except SyntaxError:
        return None
    literals, methods = [], []
    for node in ast.walk(module):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str) and DOTTED.match(node.value):
                literals.append(node.value.split(":")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for deco in node.decorator_list:
                if (isinstance(deco, ast.Call) and getattr(deco.func, "id", getattr(deco.func, "attr", "")) == "method"
                        and deco.args and isinstance(deco.args[0], ast.Constant) and isinstance(deco.args[0].value, str)):
                    methods.append(deco.args[0].value)
    return Facts(list(run_imports(path, module, resolve_from)), literals, methods)


def kept_facts(root: Path) -> Kept:
    """:func:`read_facts` with its answers kept; a row is the fields of :class:`Facts`, in their order."""
    here = Path(__file__).resolve().parent
    readers = (__file__, here / "god_file_domain_layers.py", here / "god_file_scope.py")
    return Kept(shared_folder(root), "feature-map", read_facts, readers)
