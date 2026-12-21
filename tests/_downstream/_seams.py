"""Test seams: helpers only tests call, moved out of production.

Each one was a production function with no production caller (the dead-code
queue's TEST SEAM class, ``Harness_Brain/20 — Active Initiatives/
dead-code-burn-down-queue.md``). It reaches into the module it serves and does
exactly what the production copy did; the tombstone registry keeps the
production name from growing back.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from agent_runtime.chat_turn import repo_context as _rc
from agent_runtime.vocabulary import TEXT_SECRET_VALUE_ASSIGNMENT_RE

__all__ = [
    "CREDENTIAL_KEYS",
    "IN_MODULE_SEAMS",
    "READ_ONLY_ALLOWLIST_PROFILE",
    "RepoContextExcerpt",
    "RepoExecutionContext",
    "active_workspace_lifts",
    "is_credential_key",
    "palette_colors",
    "repo_execution_context_for_task",
    "reset_runtime_resolve_cache",
    "run_queued_sends_once",
]


#: Test seams that STAY in their production module, by ruling (plan
#: ``l5-17-test-only-names-2026-10-15``, bucket B, owner-approved 2026-10-15).
#: Each one reads or resets a module PRIVATE — a cache, a per-thread counter, an
#: in-flight table — so moving it here would need a public hook into that
#: private, a worse seam than the one that exists. ``path::Name`` (or
#: ``path::Class.method``): the spelling ``scripts/refactor_census.py`` reads
#: (by AST, never by import) to stop offering them as test-only DECIDE rows.
#: ``tests/scripts/test_refactor_census_downstream.py`` resolves every entry
#: against the live module, so a stale one is a red.
IN_MODULE_SEAMS = (
    "agent_runtime/chat_turn/engine/chat_root_send_runner.py::QueuedSendRunner.busy_roots",
    "agent_runtime/store/cached_event_log.py::_event_view_cache_clear",
    "agent_runtime/vocabulary/client_requests.py::ClientRequests.open_count",
    "agent_runtime/store/parse_cache.py::clear_parse_cache",
    "agent_runtime/agents/profiles/provider_readiness.py::_provider_issue_cache_clear",
    "agent_runtime/skills/root_registry.py::clear_root_registry_cache",
    "agent_runtime/skills/root_registry.py::reset_skill_root_walks_for_tests",
    "agent_runtime/skills/root_registry.py::skill_root_rebuilds_this_thread",
    "agent_runtime/skills/root_registry.py::skill_root_walks_this_thread",
    "scripts/charsheet_payload_contract.py::build_flag_inventory",
    "agent_runtime/observability/agent_init.py::tool_defs_cache_hits_this_thread",
)

#: The launcher-allowlist PROFILE ROW a ``read_only`` admission's tool set was
#: compiled from (``agent_runtime.mcp.vocabulary.READ_ONLY_INCLUDED_TOOLS``).
#: Production never read it; the parity tests look the row up by it.
READ_ONLY_ALLOWLIST_PROFILE = "reviewer"


def active_workspace_lifts(realm):
    """The lift markers that currently say "this id is NOT deleted"."""

    from agent_runtime.store.ledgers import workspace_lift_is_active

    return [lift for lift in (getattr(realm, "workspace_lifts", None) or []) if workspace_lift_is_active(lift)]


@dataclass(frozen=True, slots=True)
class RepoExecutionContext:
    """Redaction-safe execution context for a task's affected repository."""

    workdir: Path
    repo_label: str
    source: str
    context_files: tuple[str, ...] = field(default_factory=tuple)
    context_excerpts: tuple[RepoContextExcerpt, ...] = field(default_factory=tuple)

    @property
    def context_loaded_label(self) -> str:
        return ", ".join(self.context_files) if self.context_files else "none"


@dataclass(frozen=True, slots=True)
class RepoContextExcerpt:
    label: str
    content: str
    truncated: bool = False


def repo_execution_context_for_task(task, explicit_workdir=None) -> RepoExecutionContext | None:
    """Resolve the first safe affected repo workdir for persona execution.

    Returns None when the task has no affected repos. Raises ValueError when the
    task supplied affected repos but none resolve safely, matching command-proof
    fail-closed behavior.
    """

    if explicit_workdir is not None:
        workdir = Path(explicit_workdir).expanduser()
        if not workdir.is_dir():
            raise ValueError("affected repo workdir does not exist or is not a directory")
        return _context_for_workdir(workdir, source="explicit")

    affected_repos = [str(repo).strip() for repo in (getattr(task, "affected_repos", []) or []) if str(repo).strip()]
    for repo in affected_repos:
        resolved = _rc.resolve_affected_repo_workdir(repo)
        if resolved is not None:
            source = _rc._normalize_repo_alias(repo) or "absolute"
            return _context_for_workdir(resolved, source=source)

    if affected_repos:
        raise ValueError(
            "could not resolve a valid affected repo workdir; "
            f"affected_repos={_rc.safe_affected_repo_labels(affected_repos)!r}"
        )
    return None


def _context_for_workdir(workdir: Path, *, source: str) -> RepoExecutionContext:
    resolved = workdir.resolve()
    context_files = _project_context_files(resolved)
    source_alias = str(source or "").removesuffix("-worktree")
    repo_label = _rc._REPO_ALIAS_DISPLAY_LABELS.get(source_alias, _rc._safe_repo_label(resolved.name))
    return RepoExecutionContext(
        workdir=resolved,
        repo_label=repo_label,
        source=_rc._safe_repo_label(source) or "repo",
        context_files=context_files,
        context_excerpts=_project_context_excerpts(resolved),
    )


def _project_context_files(workdir: Path) -> tuple[str, ...]:
    loaded: list[str] = []
    for canonical, candidates in (
        (".hermes.md", (".hermes.md", "HERMES.md")),
        ("AGENTS.md", ("AGENTS.md", "agents.md")),
        ("CLAUDE.md", ("CLAUDE.md", "claude.md")),
        (".cursorrules", (".cursorrules",)),
    ):
        if any((workdir / candidate).is_file() for candidate in candidates):
            loaded.append(canonical)
    cursor_rules = workdir / ".cursor" / "rules"
    try:
        if cursor_rules.is_dir() and any(path.suffix == ".mdc" for path in cursor_rules.iterdir()):
            loaded.append(".cursor/rules/*.mdc")
    except OSError:
        pass
    return tuple(loaded)


def _project_context_excerpts(workdir: Path) -> tuple[RepoContextExcerpt, ...]:
    excerpts: list[RepoContextExcerpt] = []
    total_chars = 0
    for label, candidates in (
        (".hermes.md", (".hermes.md", "HERMES.md")),
        ("AGENTS.md", ("AGENTS.md", "agents.md")),
        ("CLAUDE.md", ("CLAUDE.md", "claude.md")),
        (".cursorrules", (".cursorrules",)),
    ):
        path = next((workdir / candidate for candidate in candidates if (workdir / candidate).is_file()), None)
        if path is None:
            continue
        remaining = _MAX_CONTEXT_TOTAL_CHARS - total_chars
        if remaining <= 0:
            break
        excerpt = _read_context_excerpt(path, label=label, char_limit=min(_MAX_CONTEXT_FILE_CHARS, remaining))
        if excerpt is None:
            continue
        total_chars += len(excerpt.content)
        excerpts.append(excerpt)
    return tuple(excerpts)


def _read_context_excerpt(path: Path, *, label: str, char_limit: int) -> RepoContextExcerpt | None:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    text, line_truncated = _sanitize_context_text(raw)
    if not text:
        return None
    truncated = line_truncated or len(text) > char_limit
    if truncated:
        text = text[:char_limit].rstrip()
    return RepoContextExcerpt(label=label, content=text, truncated=truncated)


def _sanitize_context_text(raw: str) -> tuple[str, bool]:
    lines: list[str] = []
    truncated = False
    for line in raw.replace("\x00", "").splitlines():
        clean = line.rstrip()
        if _SECRET_ASSIGNMENT_RE.search(clean):
            clean = _SECRET_ASSIGNMENT_RE.sub(lambda match: f"{match.group(1)}=<redacted>", clean)
        if len(clean) > _MAX_CONTEXT_LINE_CHARS:
            clean = f"{clean[:_MAX_CONTEXT_LINE_CHARS].rstrip()} ... [truncated]"
            truncated = True
        lines.append(clean)
    return "\n".join(lines).strip(), truncated


_MAX_CONTEXT_FILE_CHARS = 2500
_MAX_CONTEXT_TOTAL_CHARS = 7000
_MAX_CONTEXT_LINE_CHARS = 500
# Single-homed in ``agent_runtime.vocabulary.redaction`` (see the header there: every
# local spelling of this rule was blind to JSON). The surgical value shape is
# deliberate — a repo-context excerpt is fed back to an agent, so the text
# around a removed value must stay readable.
#
# Group contract changed with the move: group(1) is now the KEY ALONE, where
# the retired local spelling captured "key + separator". The substitution below
# re-emits the ``=`` explicitly, so the rendered output is unchanged for the
# ``KEY=value`` form and normalized (``:`` -> ``=``) for the ``key: value`` one.
_SECRET_ASSIGNMENT_RE = TEXT_SECRET_VALUE_ASSIGNMENT_RE


def reset_runtime_resolve_cache() -> None:
    """Drop every memoized runtime resolution, as a fresh process would.

    Dead-code queue row (R3 TEST SEAM, lane h10-fhrel 2026-09-29): no production
    caller; ``tests/agent_runtime/conftest.py`` resets around every test.
    """

    from agent_runtime.chat_turn import operator_turn_runtime as _execute

    _execute._RUNTIME_RESOLVE_MEMO.clear()


# ── The charsheet palette reader, from ``agent_runtime.agents.characters.charsheet.palette`` ───────────
# Plan l5-17-test-only-names (bucket D, lane h5-deadcode): no production caller;
# the pipeline suites assert the locked image's colours against it.


def palette_colors(palette) -> list[tuple[int, int, int]]:
    """The RGB triples a palette image can produce, in palette-index order."""
    if getattr(palette, "mode", "") != "P":
        raise ValueError(f"expected a 'P'-mode palette image, got mode {getattr(palette, 'mode', None)!r}")
    raw = palette.getpalette() or []
    # Empty, not None, when there is no palette object: the unfiltered fallback
    # this used to carry was a branch no input could distinguish. `getpalette()`
    # answers out of the SAME palette object, so bytes here imply a non-empty
    # `.colors` and no bytes imply an empty `triples` — the two arms returned
    # the identical list for every reachable image, and the false one only ever
    # returned `[]` the long way round. Measured 2026-09-05 against the
    # one-armed-branch report; the equivalence is pinned in
    # the w16 branch triage.
    used = palette.palette.colors if getattr(palette, "palette", None) else {}
    triples = [tuple(raw[i : i + 3]) for i in range(0, len(raw), 3)]
    # Pillow pads the palette out to 256 entries; keep only the ones the
    # quantizer actually assigned so callers can assert set membership.
    return [triple for triple in triples if triple in used]


# ── The credential-key oracle, from ``agent_runtime.vocabulary.redaction`` ──────────────
# Dead-code queue row (lane r-deadcode): its last production reader was the
# ``_transport`` arm of ``redact_transport_tree`` (deleted ``73afa773143``); the
# workspace-clone suite asserts a spawn env carries no credential key with it.

#: Mapping keys whose value is a credential, spelled with ``-`` (``_`` folds).
CREDENTIAL_KEYS = frozenset({
    "authorization", "proxy-authorization", "api-key", "apikey", "x-api-key",
    "cookie", "set-cookie", "access-token", "refresh-token",
})


def is_credential_key(key: object) -> bool:
    """Is ``key`` a credential-bearing header or field name (``_`` and ``-`` alike)?"""

    return str(key).strip().lower().replace("_", "-") in CREDENTIAL_KEYS


# ── One waited-out pass of the queued-send runner ────────────────────────────
# Fork-hygiene row (lane r-deadcode): production's ``run_queued_sends_once`` was
# a synchronous copy of ``QueuedSendRunner.dispatch_once``'s loop that no serve
# ran. The suites now drive the REAL dispatcher and wait its workers out.


def run_queued_sends_once(policy, *, timeout: float = 30.0) -> dict[str, int]:
    """``QueuedSendRunner(policy).dispatch_once()``, then wait until every worker it started ended.

    Returns the dispatcher's own tally (``dispatched`` / ``busy`` / ``occupied``).
    """

    from agent_runtime.chat_turn import QueuedSendRunner

    runner = QueuedSendRunner(policy)
    try:
        tally = runner.dispatch_once()
        deadline = time.monotonic() + timeout
        while runner.busy_roots():
            if time.monotonic() > deadline:
                raise TimeoutError(f"queued-send workers still running: {sorted(runner.busy_roots())}")
            time.sleep(0.01)
    finally:
        runner.shutdown(wait=True)
    return tally
