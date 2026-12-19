"""The two Wave 0 gates that read something other than the census: git history and the live harness.

Split from ``scripts/god_file_probe.py`` (whose population, parse cache and git
helper it imports) so the probe stays under the 800-code-line ceiling it
enforces. W0-G2 reads first-parent history after the Wave 0 landing; W0-G4
reads the runtime harness entry module (``hermes_cli.harness_parts.entry``). Gates:
``tests/tooling/test_refactor_stays_downstream.py`` and
``tests/tooling/test_harness_namespace_is_thin.py``.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

from scripts.god_file_probe import FIXTURES, ROOT, _git, _tree, fork_production_files


# ── W0-G2: the upstream fence on refactor commits ───────────────────────────

FENCE_ANCHOR_SUBJECT = "test(tooling): W0 —"
REFACTOR_PREFIX = "refactor("


def fence_anchor(root: Path = ROOT) -> str | None:
    """The first-parent Wave 0 landing commit: the fence reads history after it."""
    shas = _git(root, "log", "--first-parent", "--format=%H", "--fixed-strings", f"--grep={FENCE_ANCHOR_SUBJECT}", "HEAD")
    for sha in shas.split():
        if _git(root, "log", "-1", "--format=%s", sha).startswith(FENCE_ANCHOR_SUBJECT):
            return sha
    return None


def fence_crossings(root: Path, upstream: frozenset[str], base: str) -> list[tuple[str, str, str]]:
    """``(sha, subject, path)`` for every upstream path a first-parent ``refactor(`` commit after
    ``base`` changed.

    First-parent, because an upstream merge's second parent carries upstream's
    own ``refactor(...)`` commits, which are not the fork's. One ``git log`` walk names
    every commit's files: a ``diff-tree`` per commit ran 200 processes, each lazily
    fetching trees in a ``tree:0`` partial clone, and timed the gate out.
    """
    walk = _git(root, "log", "--first-parent", "--diff-merges=first-parent", "--name-only",
                "--format=%x00%H %s", f"{base}..HEAD")
    out = []
    for record in walk.split("\0")[1:]:
        header, _, names = record.partition("\n")
        sha, _, subject = header.partition(" ")
        if subject.startswith(REFACTOR_PREFIX):
            out += [(sha, subject, path) for path in sorted(set(names.split()) & upstream)]
    return out


def fence_violations(root: Path, upstream: frozenset[str], base: str,
                     admitted: frozenset[tuple[str, str]] = frozenset()) -> list[str]:
    """:func:`fence_crossings`, rendered, minus the ``(sha, path)`` pairs in ``admitted``."""
    return [f"{sha[:10]} {subject!r} touches upstream {path}"
            for sha, subject, path in fence_crossings(root, upstream, base) if (sha, path) not in admitted]


#: Landed crossings the fence admits. History cannot be rewritten, so a crossing that is already
#: on ``main`` would red the gate forever; a row here names the FULL sha, the one path and why that
#: edit is fork-owned. A row may only name a real crossing (the gate reds a stale one), so the
#: ledger cannot outlive the history it excuses. New refactor work still never crosses.
FENCE_ADMITTED = FIXTURES / "refactor_fence_admitted.json"


def admitted_crossings(path: Path = FENCE_ADMITTED) -> dict[tuple[str, str], str]:
    """``{(sha, path): reason}`` from the admitted-crossings ledger."""
    rows = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else []
    return {(row["commit"], row["path"]): row["reason"] for row in rows}


# ── W0-G4: the thin harness namespace ───────────────────────────────────────

HARNESS_MODULE = "hermes_cli.harness_parts.entry"
#: downstream-god-file-refactor.md §0.4: the names production imports FROM the harness.
#: §0.4 also listed ``_cmd_characters_{list,status,sprite,thumb}``; their one
#: importer (``agent_runtime.agents.characters.verbs.payload_contract``) imports them from
#: ``characters.verbs.commands`` since lane H2, so they left the list.
HARNESS_ALLOWLIST = frozenset({"build_parser", "emit_harness_error"})


def is_repo_module(name: str | None, root: Path = ROOT) -> bool:
    if not name:
        return False
    stem = root / name.replace(".", "/")
    return stem.with_suffix(".py").is_file() or (stem / "__init__.py").is_file()


def borrowed_callables(module) -> list[str]:
    """Callables ``module`` binds that ANOTHER repo module defines, outside the allowlist.

    The plan's full form (§2 Wave 0, W0-G4): the harness binds no borrowed
    callable at all, READ OR NOT. An unread one is a re-export shim (a patch on
    ``module.NAME`` lands on a binding no code looks up — a no-op that passes,
    §0.4); a read one means a body that belongs in a part still lives in the
    entry file. Parts are bound as MODULES (never callables), which is how the
    entry reaches the parser tree. The allowlist is what production imports
    FROM the harness.
    """
    import types

    out = []
    for name, value in sorted(vars(module).items()):
        if name.startswith("__") or not callable(value) or isinstance(value, types.ModuleType):
            continue
        owner = getattr(value, "__module__", None)
        if owner == module.__name__ or not is_repo_module(owner) or name in HARNESS_ALLOWLIST:
            continue
        out.append(f"{name} (from {owner})")
    return out


def exec_sites(root: Path = ROOT) -> list[str]:
    """Every ``exec(...)`` call in a fork file under ``hermes_cli/``."""
    sites = []
    for path in fork_production_files(root):
        if not path.startswith("hermes_cli/"):
            continue
        tree = _tree(root, path)
        for node in ast.walk(tree) if tree is not None else ():
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "exec":
                sites.append(f"{path}:{node.lineno}")
    return sites
