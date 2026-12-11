"""W0-G3's body normalizer: a function's hash with its name, annotations, parameters and locals alpha-renamed.

Split out of ``scripts/god_file_probe.py`` (the census every Wave 0 gate reads) so the probe stays under its
own W0-G1 size ceiling; ``god_file_chunks.duplicate_chunk`` hashes each unit through it, and the probe's
``duplicate_census`` groups the hashes. Pure ``ast``: it reads no tree and no fixture.
"""

from __future__ import annotations

import ast
import hashlib
from typing import Callable, Iterator

try:  # imported as ``scripts.god_file_body_hash`` (the gates)
    from scripts.god_file_scope import is_str as _is_str
except ImportError:  # run beside the probe as a script: ``scripts/`` is sys.path[0]
    from god_file_scope import is_str as _is_str

MIN_DUPLICATE_BODY_LINES = 4
_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _strip_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    if body and isinstance(body[0], ast.Expr) and _is_str(body[0].value):
        return body[1:]
    return body


def _bound_names(node: ast.AST) -> Iterator[str]:
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            yield child.id
        elif isinstance(child, ast.ExceptHandler) and child.name:
            yield child.name


def _rename_name(node: ast.Name, mapping: dict[str, str]) -> None:
    node.id = mapping.get(node.id, node.id)


def _rename_arg(node: ast.arg, mapping: dict[str, str]) -> None:
    if node.arg in mapping:
        node.arg = mapping[node.arg]
        node.annotation = None


def _rename_handler(node: ast.ExceptHandler, mapping: dict[str, str]) -> None:
    if node.name:
        node.name = mapping.get(node.name, node.name)


#: Alpha-renaming as a table: one renamer per node type that carries a bindable name.
_RENAMERS: dict[type, Callable[..., None]] = {
    ast.Name: _rename_name,
    ast.arg: _rename_arg,
    ast.ExceptHandler: _rename_handler,
}


def normalized_body_hash(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    """Hash of a unit with name, annotations, parameters AND locals alpha-renamed.

    ``None`` when the docstring-stripped body renders under the minimum.
    """
    clone = ast.parse(ast.unparse(node)).body[0]
    assert isinstance(clone, _FUNCS)
    clone.body = _strip_docstring(clone.body)
    if not clone.body:
        return None
    rendered = "\n".join(ast.unparse(stmt) for stmt in clone.body)
    if len(rendered.splitlines()) < MIN_DUPLICATE_BODY_LINES:
        return None
    clone.name = "_"
    clone.returns = None
    clone.decorator_list = []
    args = clone.args
    mapping: dict[str, str] = {}
    for arg in (
        *args.posonlyargs,
        *args.args,
        *([args.vararg] if args.vararg else []),
        *args.kwonlyargs,
        *([args.kwarg] if args.kwarg else []),
    ):
        mapping.setdefault(arg.arg, f"_v{len(mapping)}")
        arg.annotation = None
    for name in _bound_names(clone):  # locals, in first-binding order
        mapping.setdefault(name, f"_v{len(mapping)}")
    for child in ast.walk(clone):
        renamer = _RENAMERS.get(type(child))
        if renamer is not None:
            renamer(child, mapping)
    return hashlib.sha256(ast.unparse(clone).encode()).hexdigest()[:16]
