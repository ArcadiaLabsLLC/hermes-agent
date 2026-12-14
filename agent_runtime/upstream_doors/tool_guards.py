"""The tools' private helpers: tool search's BM25 scorer, the terminal's guards, foreground timeouts, env bridge and host-pid kill, the file tools' path resolution and the smart-approval verdict setting.

Hook-PR rows (each door goes when upstream publishes its name):
- ``FH-UP-THE-TOOL-REGISTRY-PUBLISHES-ITS-REGISTRATION-GENERATION``
- ``FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER``
- ``FH-UP-THE-TERMINAL-FILE-AND-APPROVAL-TOOLS-PUBLISH-THEIR-GUARDS-PATHS-AND-TIMEOUTS``
"""

from __future__ import annotations


__layer__ = "models"
__all__ = [
    "approval_verdict_reasoning",
    "effective_approval_mode",
    "ensure_terminal_env_bridged",
    "file_tool_path_for_task",
    "looks_like_help_or_version_command",
    "strip_quotes",
    "terminal_foreground_timeouts",
    "terminate_host_pid",
    "tool_registry_generation",
    "tool_search_bm25_score",
    "tool_search_corpus_stats",
    "valid_approval_modes",
]


def tool_search_corpus_stats(catalog: list) -> tuple[list[int], float, dict[str, int], int]:
    """``tools.tool_search_catalog._corpus_stats`` — the BM25 statistics tool search ranks a
    catalog with (doc lengths, average length, document frequency, count). Hook-PR row
    ``FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER``: publish ``corpus_stats``."""
    from tools.tool_search_catalog import _corpus_stats

    return _corpus_stats(catalog)


def tool_search_bm25_score(query_tokens: list[str], doc_tokens: list[str], doc_lengths: list[int],
                           avg_dl: float, doc_freq: dict[str, int], n_docs: int) -> float:
    """``tools.tool_search_catalog._bm25_score`` — one document's BM25 score, upstream's
    constants. Hook-PR row ``FH-UP-TOOL-SEARCH-PUBLISHES-ITS-BM25-SCORER``: publish
    ``bm25_score``."""
    from tools.tool_search_catalog import _bm25_score

    return _bm25_score(query_tokens, doc_tokens, doc_lengths, avg_dl, doc_freq, n_docs)


def looks_like_help_or_version_command(command: str) -> bool:
    """``tools.terminal_tool_guards._looks_like_help_or_version_command`` — read by ``terminal_policy``."""
    from tools.terminal_tool_guards import _looks_like_help_or_version_command

    return _looks_like_help_or_version_command(command)


def strip_quotes(text: str) -> str:
    """``tools.terminal_tool_guards._strip_quotes`` — read by ``terminal_policy``."""
    from tools.terminal_tool_guards import _strip_quotes

    return _strip_quotes(text)


def terminal_foreground_timeouts(terminal: object) -> tuple[int, int]:
    """``(default, cap)`` seconds of a FOREGROUND ``terminal`` call: the
    resolved ``tools.terminal_tool._get_env_config()["timeout"]`` and the public
    ``FOREGROUND_MAX_TIMEOUT`` — the two numbers ``_plan_execution`` decides a
    call's deadline from. Read by ``getattr`` on the module the caller already
    holds (never imported here). Raises when either is missing; the caller
    degrades to "no timeout known".
    Widening candidate: publish ``terminal_tool.effective_foreground_timeout()``."""
    config = terminal._get_env_config()
    return int(config["timeout"]), int(terminal.FOREGROUND_MAX_TIMEOUT)


def terminate_host_pid(pid: int, expected_start: int | None) -> None:
    """``terminal_backends.process_registry.ProcessRegistry._terminate_host_pid`` — the
    identity-verified tree-kill, read by the build sweep and build control
    (``agent_runtime/running_work/running/builds``). Held widening row
    (ruling Q7, ``upstream-footprint-ledger.md``): publish
    ``ProcessRegistry.terminate_host_pid``. Raises what the upstream helper
    raises; the caller is best-effort by contract."""
    from terminal_backends.process_registry import ProcessRegistry

    ProcessRegistry._terminate_host_pid(int(pid), expected_start)


def ensure_terminal_env_bridged() -> None:
    """``tools.terminal_tool._ensure_terminal_env_bridged``: copy the terminal config into ``TERMINAL_*`` env once,
    called by ``profile_runner.workdir`` (only where the terminal tool runs) before it snapshots that scope."""
    from tools.terminal_tool import _ensure_terminal_env_bridged

    _ensure_terminal_env_bridged()


def file_tool_path_for_task(filepath: str, task_id: str = "default"):
    """``terminal_backends.workspace_paths._resolve_path_for_task`` — the path a file tool's ``path`` argument
    names for *task_id*, resolved as the file tools resolve it (a ``Path`` on the host, a
    ``PurePosixPath`` for a container or remote task). Lens's undo (``agent_runtime/lens/undo.py``)
    snapshots exactly the file the tool is about to write."""

    from terminal_backends.workspace_paths import _resolve_path_for_task

    return _resolve_path_for_task(filepath, task_id)


def approval_verdict_reasoning() -> dict | None:
    """The smart-approval guardian's reasoning setting for its one-word verdict (thinking off unless the
    operator set ``auxiliary.approval`` reasoning) — read so Lens's fork-owned guardian call
    (``agent_runtime/lens/guardian.py``) sends exactly what the shell guardian sends."""

    from approval.smart import _verdict_reasoning

    return _verdict_reasoning()


def effective_approval_mode() -> str:
    """Read the active policy after the native hosted-room and task checks."""
    from approval.context import _get_approval_mode

    return _get_approval_mode()


def valid_approval_modes() -> tuple[str, ...]:
    """The native policy vocabulary in precedence order."""
    from approval.context import _VALID_MODES

    return _VALID_MODES


def tool_registry_generation() -> int:
    """Read the registration counter under the registry's own lock."""
    from tools.registry import registry

    return registry.generation
