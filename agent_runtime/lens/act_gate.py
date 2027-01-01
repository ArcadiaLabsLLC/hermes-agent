"""The gate every tool call passes: is this thread's turn an armed ``act`` turn, and if so what does it say.

Apart from ``act`` (which judges), because every chat's every call comes here and hardly any is a Lens turn's: this
module loads nothing of Lens's rules or store.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from agent_runtime.chat_tools import may_change

if TYPE_CHECKING:
    from .act import ActTurn

__layer__ = "lanes"

logger = logging.getLogger(__name__)

#: The only non-mutating calls that bring no outside text into the turn: Lens's own typed reads, the tool
#: catalog bridge and a question to the owner. ANY other read (a web or browser read, an MCP read,
#: ``read_file``, ``skill_view`` ...) may carry an instruction, so after it nothing acts alone (W9,
#: RT-LENS-ACT-TAINT-ONLY-WEB-AND-BROWSER: a prefix list missed every read it did not name).
TYPED_ONLY_READS = frozenset({"clarify", "lens_read", "tool_call", "tool_describe", "tool_search"})
PROPOSED_TEXT = ("Sent to the owner as a proposal ({why}): '{tool}' did not run. The owner approves or denies it "
                 "in Eternia. Carry on without it and say in your report what you proposed and why.")

_ARMED: dict[str, ActTurn] = {}
_ARMED_LOCK = threading.Lock()


@contextmanager
def armed_act_turn(turn: ActTurn, key: str | None = None) -> Iterator[ActTurn]:
    """Bind ``turn`` to its client message id for the ``with`` block: ``turn.turn_id``, or the ``key`` the session
    owner gave the turn."""

    key = key or turn.turn_id
    with _ARMED_LOCK:
        _ARMED[key] = turn
    try:
        yield turn
    finally:
        with _ARMED_LOCK:
            if _ARMED.get(key) is turn:
                del _ARMED[key]


def armed_act(turn_id: str) -> ActTurn | None:
    with _ARMED_LOCK:
        return _ARMED.get(turn_id)


def _current() -> ActTurn | None:
    from agent_runtime.vocabulary import current_persona_turn_agent

    agent = current_persona_turn_agent()
    key = str(getattr(agent, "_persona_chat_client_message_id", None) or "")
    with _ARMED_LOCK:
        return _ARMED.get(key) if key else None


def act_gate_armed() -> bool:
    """Whether this thread's turn is an ``act`` turn whose mutating calls :func:`gate_tool_call` judges."""

    return _current() is not None


def gate_tool_call(tool_name: Any = None, args: Any = None, tool_call_id: Any = None,
                   task_id: Any = None) -> str | None:
    """The ``pre_tool_call`` gate: None lets the call run; a string is the refusal the model reads."""

    if not _ARMED:
        return None
    turn = None
    try:
        turn = _current()
        if turn is None:
            return None
        name = str(tool_name or "")
        if not may_change(name):
            if name not in TYPED_ONLY_READS:
                turn.read(name, args, str(tool_call_id or "") or None, str(task_id or "") or None)
            return None
        return turn.decide(name, args if isinstance(args, dict) else {}, str(tool_call_id or "") or None,
                           str(task_id or "") or None)
    except Exception:
        logger.warning("lens act gate failed", exc_info=True)
        return None if turn is None else PROPOSED_TEXT.format(tool=tool_name, why="the check failed")


def finish_tool_call(tool_call_id: Any = None, status: Any = None) -> None:
    """The ``post_tool_call`` tap: an allowed call's receipt reads ``ran`` or ``failed``."""

    if not _ARMED or not tool_call_id:
        return
    try:
        turn = _current()
        if turn is not None:
            turn.finish(str(tool_call_id), status == "ok")
    except Exception:
        logger.debug("lens act finish failed", exc_info=True)
