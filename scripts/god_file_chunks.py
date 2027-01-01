"""The census's per-chunk worker functions: what ``scripts/census_pool.py`` maps (FH-PREPUSH-CAP-TIGHT).

Each is a pure function of the tree on disk for one contiguous run of files, so the name censuses
split their whole-tree walks over worker processes and merge the chunks in file order:

* :func:`vocabulary_chunk`, :func:`declared_chunk`, :func:`ladder_chunk` — W0-G5 (``god_file_probe.vocabulary``
  and ``ladder_census``);
* :func:`duplicate_chunk` — W0-G3 fork-wide (``god_file_probe.duplicate_census``);

They live outside ``god_file_probe.py`` so the probe stays under its own size ceiling; the probe
is imported when a chunk runs (it imports this module at its top).
"""

from __future__ import annotations

import ast
import hashlib
import pickle
from pathlib import Path
from typing import Iterable

try:  # imported as ``scripts.god_file_chunks`` (the gates)
    from scripts.god_file_body_hash import normalized_body_hash
except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
    from god_file_body_hash import normalized_body_hash

_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _probe_module():
    try:  # imported as ``scripts.god_file_chunks`` (the gates)
        from scripts import god_file_probe as probe
    except ImportError:  # run as a script: ``scripts/`` is sys.path[0]
        import god_file_probe as probe
    return probe


def vocabulary_chunk(paths: Iterable[str], root: Path) -> set[str]:
    """``god_file_probe.vocabulary`` over one chunk: every word its files declare."""
    probe = _probe_module()
    words: set[str] = set()
    for path in paths:
        tree = probe._tree(root, path)
        if tree is not None:
            words |= probe._vocabulary_strings(tree)
    return words


Skeletons = dict[str, "tuple[ast.stmt, ...] | None"]


def declared_chunk(paths: Iterable[str], root: Path) -> tuple[dict[str, frozenset[str]], Skeletons, set[str]]:
    """``ladder_census``'s first pass over one chunk: what each module declares, each one's binding
    skeleton (``god_file_scope.binding_skeleton``) and the repo files its imports, deferred ones
    too, may reach."""
    scope_of = _probe_module()._scope
    paths = list(paths)
    skeletons: Skeletons = {}
    reach: set[str] = set()
    for path in paths:
        parsed = scope_of.tree(root, path)
        skeletons[path] = scope_of.binding_skeleton(parsed)
        if parsed is not None:
            reach |= scope_of.reach_targets(root, path, scope_of.import_nodes(parsed))
    return scope_of.declared_vocabularies(root, paths), skeletons, reach


def skeleton_chunk(paths: Iterable[str], root: Path) -> tuple[Skeletons, set[str]]:
    """The skeletons of modules the census only REACHES, and what their top-level imports reach."""
    scope_of = _probe_module()._scope
    skeletons: Skeletons = {}
    reach: set[str] = set()
    for path in paths:
        skeleton = scope_of.binding_skeleton(scope_of._source_cache.tree(root / path, keep=False))
        skeletons[path] = skeleton
        reach |= scope_of.reach_targets(root, path, skeleton or ())
    return skeletons, reach


#: The digest of the skeleton table this process last loaded: a worker runs several chunks.
_LOADED: list[bytes] = [b""]


def pack_skeletons(skeletons: Skeletons) -> bytes:
    """The table pickled ONCE for every chunk (~3 MB of nodes: re-pickled per submit, the parent
    spent seconds serializing it)."""
    return pickle.dumps(skeletons, protocol=pickle.HIGHEST_PROTOCOL)


def ladder_chunk(
    paths: Iterable[str], root: Path, declared: dict[str, frozenset[str]], skeletons: bytes = b""
) -> dict[tuple[str, str, str, str], int]:
    """``ladder_census``'s rows for one chunk, the vocabularies in reach read off ``declared`` and a
    reached module's bindings off ``skeletons`` (:func:`pack_skeletons`; no re-parse in the worker)."""
    probe = _probe_module()
    scope_of = probe._scope
    digest = hashlib.sha256(skeletons).digest()
    if skeletons and _LOADED[0] != digest:
        scope_of.preload_skeletons(root, pickle.loads(skeletons))
        _LOADED[0] = digest
    out: dict[tuple[str, str, str, str], int] = {}
    for path in paths:
        tree = probe._tree(root, path)
        if tree is None:
            continue
        words = scope_of.visible_words(root, path, declared) or frozenset()
        scope = scope_of.file_scope(root, path)
        for unit in probe.iter_units(path, tree):
            for kind, subject, arms in probe._ladders_in(unit.node.body, scope.strlike):
                key = (path, unit.qualname, kind, subject)
                out[key] = max(out.get(key, 0), arms)
            for word, hits in probe._unit_vocab(unit, words, scope).items():
                out[(path, unit.qualname, "vocab", word)] = hits
    return out


def duplicate_chunk(paths: Iterable[str], root: Path) -> list[tuple[str, str, str, str]]:
    """``(digest, path, qualname, helper)`` per hashed unit of a chunk; ``helper`` is the name of a
    private module-level helper (``_x``, not dunder), else empty."""
    probe = _probe_module()
    out: list[tuple[str, str, str, str]] = []
    for path in paths:
        tree = probe._tree(root, path)
        if tree is None:
            continue
        for unit in probe.iter_units(path, tree):
            digest = normalized_body_hash(unit.node)
            if digest is None:
                continue
            name = unit.node.name
            private = unit.module_level and name.startswith("_") and not name.startswith("__")
            out.append((digest, path, unit.qualname, name if private else ""))
    return out
