"""Repo grounding for a mission-chat turn — which directory the turn runs in.

This module is the resolution POLICY only. It reuses the existing seam rather
than inventing a parallel one: the answer is handed to
``AgentRunRequest.workdir``, which ``profile_runner`` already honors (chdir +
``TERMINAL_CWD`` under ``WORKDIR_LOCK``), which is what puts the directory in
front of the ``terminal`` / ``file`` tools. Nothing here changes any tool.

The ladder (first source that resolves to a real directory wins)
---------------------------------------------------------------
1. The primary slot's bound path under an assignment.
2. The persona's own ``repo_scope`` — when it names a real directory on this machine.
3. The chat's own folder, ``chat_folder_choice.folder_of_chat``
   inside the namespace. Created when this rung is
   REACHED — a turn grounded by a rung above never creates one.
4. Nothing: the turn keeps the process cwd (upstream sets ``TERMINAL_CWD`` itself).

A pointer that does not resolve degrades to the next rung and is not re-typed here:
``profile_readiness`` / ``machine_roots`` own ``repo_scope``'s issue. A turn is never
failed by grounding.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__layer__ = "stores"

# The receipt's words (rungs, refusal reasons, the issue code) live one layer down, where the turn
# record's sanitizer can read them too; re-exported here, where every caller already imports them.
from agent_runtime.chat_turn.engine.mission_chat_workdir_words import WORKDIR_REASON_MISSING, WORKDIR_REASON_NOT_A_DIRECTORY, WORKDIR_REASON_NOT_ABSOLUTE, WORKDIR_SOURCE_CHAT_FOLDER, WORKDIR_SOURCE_PERSONA_REPO_SCOPE, WORKDIR_SOURCE_PRIMARY_SLOT, WORKDIR_SOURCE_PROCESS_CWD, WORKDIR_SOURCE_RUN_OVERRIDE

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


def resolve_mission_chat_workdir(
    *,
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
        # The PRIMARY slot's bound path under an assignment (build plan §3.3).
        (WORKDIR_SOURCE_PRIMARY_SLOT, str(primary_slot_path or "").strip() or None),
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
    persona: Any, *, primary_slot_path: str | None = None,
    chat_folder_path: str | None = None,
) -> MissionChatWorkdir:
    """:func:`resolve_mission_chat_workdir` for a live persona: the ONE place the mission-chat lane asks
    "where does this persona work?"."""

    return resolve_mission_chat_workdir(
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
        from agent_runtime.chat_turn.engine.chat_folder_choice import folder_of_chat

        return str(folder_of_chat(str(instance_id), str(chat_session_id)))
    except Exception:  # an unresolvable store root never fails a turn
        return None


def chosen_folder(store: Any, chat: Any, policy: Any) -> str | None:
    """The folder the person or a project chose for *chat*: named when it was made, or moved there since. None when
    nobody did: the one its launch policy holds is then the folder the owner process happens to sit in, and an old
    chat's is what the old engine's sat in; such a chat works where its agent's chats do (the ladder)."""

    if policy is None or chat is None:
        return None
    launch = json.loads(policy.request_json)
    # MUTATION: answer it always and test_a_chat_works_in_the_folder's unnamed chat writes beside the owner process.
    named = "cwd" in launch and launch.get("cwd_explicit") is not False and not chat.settled
    return policy.cwd if named or "workspace" in store.runtime.policy_picks(chat.root["id"]) else None


def folder_a_chat_works_in(persona: Any, instance: Any, store: Any = None, chat: Any = None) -> str | None:
    """Where the next turn of *chat* works, by the turn's own rule, for whoever shows that folder's files or skills; it
    makes no folder and reads no file in one. None while the chat's own is not there yet, and without a chat when each
    of the agent's works in its own."""

    from agent_runtime.upstream_doors import stored_chat_policy
    from agent_runtime.workspaces import load_slot_context

    root = None if chat is None else str(chat.root["id"])
    # MUTATION: answer the session row's cwd here and test_a_chats_files_are_read_where_its_turns_work reads the home.
    if root is not None and (chosen := chosen_folder(store, chat, stored_chat_policy(store, root))) is not None:
        return chosen
    slots = load_slot_context(instance, lambda *_a, **_k: None)
    primary = None if slots is None else slots.primary_path
    if (shared := mission_chat_workdir_for_persona(persona, primary_slot_path=primary).path) is not None:
        return shared
    own = chat_folder_path_for(getattr(instance, "id", None), root)
    return own if own is not None and Path(own).is_dir() else None
