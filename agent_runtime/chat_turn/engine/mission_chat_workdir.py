"""Repo grounding for a mission-chat turn — which directory the turn runs in.

Why this module exists
----------------------
``GPTPersonaRuntime.mission_chat_reply`` built its ``AgentRunRequest`` with no
``workdir`` at all, so ``profile_runner._agent_workdir(None)`` yielded without
``os.chdir`` and without exporting ``TERMINAL_CWD``: a mission-chat turn ran in
whatever cwd the serve (or CLI) process happened to hold, and every relative
path the agent used resolved against *that*. The worker lane had its own repo
grounding and ``hermes chat`` runs in the operator's own cwd; only this lane had
none — see ``docs/agent-runtime-harness/archive/2026-08-22-pre-consolidation/mission-chat-lane-gap-audit.md`` G6.

That comparison has since gone one-sided, so read it as history: S5 removed the
worker lane and S29 removed the helper it grounded through
(``persona_runtime._repo_context_for_persona``, which this docstring used to
name as if it were live). THIS module is now the only repo grounding the runtime
has — ``mission_chat_reply`` resolves a workdir through the ladder below and
hands it to ``AgentRunRequest.workdir`` on every mission-chat turn.

This module is the resolution POLICY only. It reuses the existing seam rather
than inventing a parallel one: the answer is handed to
``AgentRunRequest.workdir``, which ``profile_runner`` already honors (chdir +
``TERMINAL_CWD`` under ``WORKDIR_LOCK``), which is what puts the directory in
front of the ``terminal`` / ``file`` tools. Nothing here changes any tool.

The ladder (first source that resolves to a real directory wins)
---------------------------------------------------------------
1. The primary slot's bound path under an assignment, or its one-release alias: the
   directory holding the operator-selected workspace ``AGENTS.md``
   (``mission-chat message --agents-file``) when that file loaded for this turn. If the
   operator pointed the turn at a workspace's doctrine, that workspace is where the turn belongs.
2. The persona's own ``repo_scope`` — when it names a real directory on this machine.
3. The chat's own folder, ``chat_folder(<instance>, <chat session>)``
   inside the namespace (chat-folder plan §2.3). Created when this rung is
   REACHED — a turn grounded by a rung above never creates one.
4. Nothing: the turn keeps the process cwd (upstream sets ``TERMINAL_CWD`` itself).

A pointer that does not resolve degrades to the next rung and is not re-typed here:
``profile_readiness`` / ``machine_roots`` own ``repo_scope``'s issue. A turn is never
failed by grounding.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

__layer__ = "stores"

# The receipt's words (rungs, refusal reasons, the issue code) live one layer down, where the turn
# record's sanitizer can read them too; re-exported here, where every caller already imports them.
from agent_runtime.chat_turn.engine.mission_chat_workdir_words import WORKDIR_REASON_MISSING, WORKDIR_REASON_NOT_A_DIRECTORY, WORKDIR_REASON_NOT_ABSOLUTE, WORKDIR_SOURCE_CHAT_FOLDER, WORKDIR_SOURCE_PERSONA_REPO_SCOPE, WORKDIR_SOURCE_PRIMARY_SLOT, WORKDIR_SOURCE_PROCESS_CWD, WORKDIR_SOURCE_RUN_OVERRIDE, WORKDIR_SOURCE_WORKSPACE_AGENTS

#: The turn argument a queued send carries its per-run workdir in (``chat_turn.engine.queue_turn``).
RUN_WORKDIR_ARG = "run_workdir"


@dataclass(frozen=True, slots=True)
class MissionChatWorkdir:
    """The resolved grounding for one mission-chat turn.

    ``path`` is ``None`` when no source resolved — the deliberate "run where the
    process runs" degrade, byte-identical to the behavior before this module.
    """

    path: str | None = None
    source: str = WORKDIR_SOURCE_PROCESS_CWD

    @property
    def grounded(self) -> bool:
        return self.path is not None

    def receipt(self) -> dict[str, Any]:
        """Stable, machine-readable account of the resolution. No side effects."""

        return {
            "workdir": self.path,
            "source": self.source,
            "grounded": self.grounded,
        }


def _refusal(value: str) -> str | None:
    """Typed reason ``value`` cannot be a workdir, or ``None`` when it can.

    Filesystem faults (a disconnected network root, a permission error on the
    stat) are reported as ``missing`` rather than raised: this resolver runs on
    the path of every turn and must never be the thing that fails one.
    """

    try:
        path = Path(value).expanduser()
    except Exception:
        return WORKDIR_REASON_MISSING
    if not path.is_absolute():
        return WORKDIR_REASON_NOT_ABSOLUTE
    try:
        if path.is_dir():
            return None
        return WORKDIR_REASON_NOT_A_DIRECTORY if path.exists() else WORKDIR_REASON_MISSING
    except OSError:
        return WORKDIR_REASON_MISSING


def _resolved(value: str) -> str:
    try:
        return str(Path(value).expanduser().resolve())
    except Exception:  # pragma: no cover - resolve() on an existing dir
        return str(Path(value).expanduser())


def _workspace_root(agents_path: str | None) -> str | None:
    """The directory holding an operator-selected workspace ``AGENTS.md``."""

    text = str(agents_path or "").strip()
    if not text:
        return None
    try:
        parent = Path(text).expanduser().parent
    except Exception:  # pragma: no cover - defensive
        return None
    return str(parent) if str(parent) else None


def resolve_mission_chat_workdir(
    *,
    workspace_agents_path: str | None = None,
    repo_scope: str | None = None,
    primary_slot_path: str | None = None,
    chat_folder_path: str | None = None,
) -> MissionChatWorkdir:
    """Walk the grounding ladder; return the first real directory, typed.

    Pure policy over its inputs plus the filesystem's answer to "is this a
    directory", so the whole transition table is unit-testable with ``tmp_path``
    and no harness, config, or agent in the loop. Never raises.
    """

    for source, candidate in (
        # The PRIMARY slot's bound path under an assignment (build plan §3.3); the ``--agents-file``
        # root is its one-release alias and is never set together with it.
        (WORKDIR_SOURCE_PRIMARY_SLOT, str(primary_slot_path or "").strip() or None),
        (WORKDIR_SOURCE_WORKSPACE_AGENTS, _workspace_root(workspace_agents_path)),
        (WORKDIR_SOURCE_PERSONA_REPO_SCOPE, str(repo_scope or "").strip() or None),
        (WORKDIR_SOURCE_CHAT_FOLDER, str(chat_folder_path or "").strip() or None),
    ):
        if candidate and source == WORKDIR_SOURCE_CHAT_FOLDER:
            candidate = _created_chat_folder(candidate)
        if candidate and _refusal(candidate) is None:
            return MissionChatWorkdir(path=_resolved(candidate), source=source)

    return MissionChatWorkdir()


def _created_chat_folder(path: str) -> str | None:
    """The chat folder, created on the first turn that reaches its rung; ``None`` when it cannot be."""

    folder = Path(path)
    if not folder.is_absolute():
        return None
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:  # a turn is never failed by grounding: degrade to the next rung
        return None
    return str(folder)


def mission_chat_workdir_for_persona(
    persona: Any, *, workspace_agents_path: str | None = None, primary_slot_path: str | None = None,
    chat_folder_path: str | None = None,
) -> MissionChatWorkdir:
    """:func:`resolve_mission_chat_workdir` for a live persona: the ONE place the mission-chat lane asks
    "where does this persona work?"."""


    return resolve_mission_chat_workdir(
        workspace_agents_path=workspace_agents_path,
        repo_scope=getattr(persona, "repo_scope", None),
        primary_slot_path=primary_slot_path,
        chat_folder_path=chat_folder_path,
    )


class RunWorkdirRefused(Exception):
    """A run named its own workdir and this machine cannot use it: the turn is REFUSED, never re-grounded.

    ``reason`` is a ``WORKDIR_REASON_*`` word. A batch lane's worktree that is gone must not fall back to the
    persona's ladder, whose answer can be the operator's own checkout (RT-BATCH-RUN-WORKDIR-FAILS-OPEN).
    """

    def __init__(self, requested: str, reason: str) -> None:
        super().__init__(f"run_workdir '{requested}' {reason}")
        self.requested = requested
        self.reason = reason


def run_override_refusal(override: str | None) -> RunWorkdirRefused | None:
    """The refusal a run's own workdir earns on this machine, or ``None`` (no override, or a usable one)."""

    requested = str(override or "").strip()
    if not requested:
        return None
    reason = _refusal(requested)
    return None if reason is None else RunWorkdirRefused(requested, reason)


def with_run_override(workdir: MissionChatWorkdir, override: str | None) -> MissionChatWorkdir:
    """``workdir`` with a run's own directory on top (a batch lane runs in its worktree, plan §2.2 B5).

    A real absolute directory wins over every rung. One that is not raises :class:`RunWorkdirRefused`:
    unlike a configured workdir, a run's directory is never degraded to the ladder. No override: unchanged.
    """

    requested = str(override or "").strip()
    if not requested:
        return workdir
    refused = run_override_refusal(requested)
    if refused is not None:
        raise refused
    return MissionChatWorkdir(path=_resolved(requested), source=WORKDIR_SOURCE_RUN_OVERRIDE)


def chat_folder_path_for(instance_id: str | None, chat_session_id: str | None) -> str | None:
    """The chat-folder rung path for one persona chat, or ``None`` when either id is missing or no store root resolves."""

    if not str(instance_id or "").strip() or not str(chat_session_id or "").strip():
        return None
    try:
        from agent_runtime.chat_turn.locations import chat_folder

        return str(chat_folder(str(instance_id), str(chat_session_id)))
    except Exception:  # an unresolvable store root never fails a turn
        return None
