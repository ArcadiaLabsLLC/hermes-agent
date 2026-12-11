"""The harness verbs' doors onto upstream internals: every ``_private`` upstream name a part reaches.

Program ruling Q5 (god-file-program-2026-09-24.md §6, §9): one adapter per fork
package. A harness part that needs a private upstream name calls the door here
instead of importing it, so the surface a weekly upstream merge can break for
the harness is THIS file — W0-G6's ``private_upstream_imports`` rows for
``harness_parts`` all live in it, and a merge that renames one names this
module in its failure.

Each door imports its upstream name at CALL time, exactly as the call sites it
replaces did: a verb that never needs a reader never pays its import, and a
test stub on the upstream module (``agent.account_usage``, ``hermes_cli.status``,
…) still reaches the call. Each door names its class from the second-door rule
(``docs/agent-runtime-harness/archive/second-doors-2026-09-24.md``): FIRST — no
public door exists upstream yet and the read is read-only, so the reach stays,
named, until one does.

Layer: ``models`` — the lowest, because every layer of the harness may need an
upstream read, and a door above its caller would be an upward import (W0-G6).
"""

from __future__ import annotations

from typing import Any, Optional

__layer__ = "models"
__all__ = [
    "ensure_terminal_env_bridged",
    "fetch_anthropic_account_usage",
    "fetch_codex_account_usage",
    "fetch_openrouter_account_usage",
    "is_session_store",
    "load_auth_store",
    "load_openai_cls",
    "session_store",
]


# ── account usage: the per-provider fetchers, around upstream's blanket swallow ──


def fetch_codex_account_usage():
    """``agent.account_usage._fetch_codex_account_usage`` — called DIRECTLY, never
    through ``fetch_account_usage``, whose blanket ``except`` erases the failure
    class (see ``usage/lanes._fetch_usage_lane``)."""
    from agent.account_usage import _fetch_codex_account_usage

    return _fetch_codex_account_usage()


def fetch_anthropic_account_usage():
    """``agent.account_usage._fetch_anthropic_account_usage`` (direct, as above)."""
    from agent.account_usage import _fetch_anthropic_account_usage

    return _fetch_anthropic_account_usage()


def fetch_openrouter_account_usage(base_url: Optional[str], api_key: Optional[str]):
    """``agent.account_usage._fetch_openrouter_account_usage`` (direct, as above)."""
    from agent.account_usage import _fetch_openrouter_account_usage

    return _fetch_openrouter_account_usage(base_url, api_key)


# ── serve boot ─────────────────────────────────────────────────────────────


def load_openai_cls() -> type:
    """``agent.process_bootstrap._load_openai_cls``: import and cache ``openai.OpenAI``."""
    from agent.process_bootstrap import _load_openai_cls

    return _load_openai_cls()


# ── agent_runtime readers (fork-hygiene row: two private reaches on main, 2026-10-16) ──


def load_auth_store(auth_file: Any) -> dict:
    """``hermes_cli.auth._load_auth_store``: the parsed ``auth.json`` at ``auth_file`` (``{}`` when absent).

    Read by ``agent_runtime.persona_seed_defaults`` for the credential pool a new persona may seed from.
    """
    from hermes_cli.auth import _load_auth_store

    return _load_auth_store(auth_file)


def ensure_terminal_env_bridged() -> None:
    """``tools.terminal_tool._ensure_terminal_env_bridged``: copy the terminal config into ``TERMINAL_*`` env once.

    Called by ``agent_runtime.profile_runner.workdir`` before it snapshots the ``TERMINAL_*`` scope.
    """
    from agent_runtime.install_roots import runs_here

    if not runs_here("tools.terminal_tool"):  # a profile with no terminal (the phone) has no env to bridge
        return
    from tools.terminal_tool import _ensure_terminal_env_bridged

    _ensure_terminal_env_bridged()


def session_store(session_db: Any) -> Any:
    """The storage interface handle behind a chat store (the ``hermes_state.SessionDB`` stand-in keeps
    it as ``_store``): ``agent_runtime._upstream_doors.session_store``, the one reach of that private
    attribute, so a harness part calls the repositories' verbs the stand-in no longer carries."""
    from agent_runtime._upstream_doors import session_store as _session_store

    return _session_store(session_db)


def is_session_store(session_db: Any) -> bool:
    """Whether :func:`session_store` reaches a store handle behind *session_db* (a fake does not)."""
    from agent_runtime._upstream_doors import is_session_store as _is_session_store

    return _is_session_store(session_db)
