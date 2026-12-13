"""Where a chat turn keeps its files under the store root: accept receipts, settle-push records, the busy-root send
queue, goal bindings and parks, each chat's scratch folder, the steer inboxes and the patch diffs.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime import install_roots

__layer__ = "models"

__all__ = [
    "chat_folder",
    "CHAT_FOLDERS_DIRNAME",
    "chat_goal_binding_path",
    "chat_goal_bindings_dir",
    "chat_goal_park_path",
    "chat_goal_parks_dir",
    "chat_root_send_queue_dir",
    "chat_turn_reservation_path",
    "chat_turn_reservations_dir",
    "CHAT_TURN_RESERVATIONS_DIRNAME",
    "chat_turn_settle_path",
    "chat_turn_settles_dir",
    "CHAT_TURN_SETTLES_DIRNAME",
    "MISSION_CHAT_STEER_DIRNAME",
    "patch_diffs_archive_dir",
    "patch_diffs_dir",
]


#: The chat lane's ACCEPT receipts and settle-push outbox, and Work's
#: machine-local tree. Named so the core cache's exclusion sets import them
#: (RT-CORE-CACHE-INPUT-FAMILIES): the first two are rewritten on every turn and
#: read by no projection section; under the third only git's own ``.git``
#: bookkeeping is excluded.
CHAT_TURN_RESERVATIONS_DIRNAME = "chat_turn_reservations"


CHAT_TURN_SETTLES_DIRNAME = "chat_turn_settles"


MISSION_CHAT_STEER_DIRNAME = "mission_chat_steer"


#: Parent of every chat's scratch folder (naming-map ruling 5,
#: ``docs/agent-runtime-harness/archive/chat-folder-in-namespace-2026-10-26.md`` §2.1).
CHAT_FOLDERS_DIRNAME = "chat_folders"


def chat_turn_reservations_dir() -> Path:
    """ACCEPT receipts for ``runtime.chat.message`` / ``runtime.chat.steer``.

    A sibling of ``agent_create_reservations`` for its reason and NOT for the
    obvious one: these receipts do not record a turn's progress. The mission
    chat turn journal already owns that, keyed on the same ``client_message_id``
    these receipts key on (see ``chat_turn_reservations`` module docstring), and
    a second progress ledger over one fact is the duplicate-authority shape this
    lane keeps retiring. What lives here is strictly the SPAWN decision — "this
    runtime already handed this id to a worker" — which the journal provably
    cannot answer because the journal's first write happens inside the chat-root
    lease, after the worker is already running.
    """
    return install_roots.store_root() / CHAT_TURN_RESERVATIONS_DIRNAME


def chat_turn_reservation_path(key_digest: str) -> Path:
    return chat_turn_reservations_dir() / f"{install_roots.safe_path_token(key_digest)}.json"


def chat_turn_settles_dir() -> Path:
    """Settle-push records: one per settled chat turn, until the launcher acks it.

    Not a turn-outcome authority (the journal is): a delivery outbox for the
    serve's ``turn_settled`` push (``chat_turn_settles``).
    """
    return install_roots.store_root() / CHAT_TURN_SETTLES_DIRNAME


def chat_turn_settle_path(settle_id: str) -> Path:
    return chat_turn_settles_dir() / f"{install_roots.safe_path_token(settle_id)}.json"


def chat_root_send_queue_dir() -> Path:
    """Operator sends accepted while their chat root was busy, waiting to run.

    One sub-directory per chat root, one JSON entry per ``client_message_id``
    (``chat_root_send_queue``). Not a turn-outcome authority (the journal is):
    the entry is deleted once its turn has run and its settle is recorded.
    """
    return install_roots.store_root() / "chat_root_send_queue"


def chat_goal_bindings_dir() -> Path:
    """Which Work run owns a chat root's goal (``chat_goal.GoalBinding``), one JSON file per root.

    The goal itself lives in upstream's SessionDB (``hermes_cli.goals.save_goal``); this records only
    the run it belongs to, so the after-turn hook can continue or settle it after a restart.
    """
    return install_roots.store_root() / "chat_goal_bindings"


def chat_goal_binding_path(root_session_id: str) -> Path:
    return chat_goal_bindings_dir() / f"{install_roots.safe_path_token(root_session_id)}.json"


def chat_goal_parks_dir() -> Path:
    """The chat goals no Work run owns that the judge parked on ``wait`` (``chat_goal.ChatGoalPark``).

    One JSON file per root: the settled turn's arguments the serve's waker forges the continuation from.
    """
    return install_roots.store_root() / "chat_goal_parks"


def chat_goal_park_path(root_session_id: str) -> Path:
    return chat_goal_parks_dir() / f"{install_roots.safe_path_token(root_session_id)}.json"


def chat_folder(instance_id: str, session_id: str, *, root: Path | None = None) -> Path:
    """``<store_root>/chat_folders/<persona_instance_id>/<chat_session_id>`` — a path, never created here.

    ``root`` is a store root the caller already holds (the conversation service's); ``None`` resolves it.
    """

    base = install_roots.store_root() if root is None else Path(root)
    return base / CHAT_FOLDERS_DIRNAME / install_roots.safe_path_token(instance_id) / install_roots.safe_path_token(session_id)


def patch_diffs_dir() -> Path:
    """The unified diff a patch tool call produced, one ``.diff`` file per call.

    Written at the agent_runtime trace boundary (never by the tools layer, which
    is upstream-shared and runs in contexts with no store). The TRACE carries
    only this file's PATH — the diff body never rides a frame, so the operator's
    viewer reads it locally at view time and nothing is shipped anywhere."""
    return install_roots.store_root() / "patch_diffs"


def patch_diffs_archive_dir() -> Path:
    """Retention target for :func:`patch_diffs_dir`: diffs evicted from the live
    dir MOVE here, same archive-never-delete discipline as
    :func:`prompt_observability_archive_dir` and with the same unbounded archive
    side. A trace row whose diff was archived renders its viewer affordance
    disabled (the path no longer resolves) — honest by construction."""
    return install_roots.store_root() / "patch_diffs_archive"
