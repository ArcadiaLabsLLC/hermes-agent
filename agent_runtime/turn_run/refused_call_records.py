"""The calls Hermes refused in a chat, kept beside its turn facts as it refuses them and joined to its rows when they are
read.

A stored row has a tool's own words and nothing that says who wrote them, so why a call was refused is never read from a
row: only a call this record names was refused.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from agent_runtime.turn_run.authority_turn_facts import REFUSED_CALLS, _chat_root, _facts_path, _kept_lines
from agent_runtime.vocabulary import RefusedCall

__layer__ = "lanes"
__all__ = ["keep_refused_call", "refused_call_codes", "with_refused_calls"]

logger = logging.getLogger(__name__)
_APPENDING = threading.Lock()  # a turn's calls may be refused at once
#: How many of a chat's refused calls one answer names, the newest: about 100 KB with ids of 50 characters.
MOST_TOLD = 1000


def keep_refused_call(session_id: str, call_id: str, refused: Mapping[str, Any]) -> None:
    """From the hook upstream tells of a blocked call, before its row is stored. Never raises: unkept, the call reads as
    one that failed."""
    try:
        if (path := _facts_path(_chat_root(session_id))) is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"tool_call_id": call_id, **refused}, ensure_ascii=False)
        with _APPENDING, path.with_suffix(REFUSED_CALLS).open("a", encoding="utf-8") as out:
            out.write(line + "\n")
    except Exception:  # health: allow BLE001 -- a record never fails the turn it is of
        logger.warning("a refused call of %s was not recorded", session_id, exc_info=True)


def with_refused_calls(session_id: str, rows: Any, home: Path | None = None) -> Any:
    """The chat's *rows*, each call Hermes refused with ``refused`` and its sentence as the result."""
    if not isinstance(rows, list) or not any(_is_result(row) for row in rows):
        return rows
    kept: dict[str, list[RefusedCall]] = {}
    for call_id, refused in _kept_refusals(session_id, home):
        kept.setdefault(call_id, []).append(refused)
    return [_joined(row, kept.get(str(row.get("tool_call_id")), ())) if _is_result(row) else row for row in rows]


def refused_call_codes(session_id: str) -> list[dict[str, str]]:
    """``[{tool_call_id, code}]`` of the chat's refused calls, each id once, the newest last and at most
    :data:`MOST_TOLD`: for a reader whose rows did not pass :func:`with_refused_calls`. Never a sentence or an argument."""
    codes: dict[str, str] = {}
    for call_id, refused in _kept_refusals(session_id):
        codes.pop(call_id, None)
        codes[call_id] = refused.code
    return [{"tool_call_id": call_id, "code": code} for call_id, code in list(codes.items())[-MOST_TOLD:]]


def _kept_refusals(session_id: str, home: Path | None = None) -> Iterable[tuple[str, RefusedCall]]:
    path = _facts_path(_chat_root(session_id, home), home)
    for line in _kept_lines(path.with_suffix(REFUSED_CALLS)) if path is not None else ():
        if (refused := _refused_call(line)) is not None:
            yield line["tool_call_id"], refused


def _refused_call(line: Mapping[str, Any]) -> RefusedCall | None:
    """A kept line's refusal; None for one not of the shape. What another Hermes wrote beside it is left out."""
    # MUTATION: build it from the line as it is and test_an_odd_line_of_the_record_is_passed_over opens no chat.
    if not all(isinstance(line.get(key), str) for key in ("tool_call_id", "code", "text")):
        return None
    optional = {key: line.get(key) for key in ("level", "group")}
    if not all(value is None or isinstance(value, str) for value in optional.values()):
        return None
    return RefusedCall(line["code"], line["text"], **optional)


def _is_result(row: Any) -> bool:
    return isinstance(row, Mapping) and row.get("role") == "tool"


def _joined(row: Mapping[str, Any], kept: Iterable[RefusedCall]) -> dict[str, Any]:
    # A provider that numbers its calls anew after a compression may use an id twice: the row holds the refusal's words.
    # MUTATION: leave the words out and test_a_call_id_used_again_is_no_refusal marks the later call.
    content = row.get("content")
    refused = next((one for one in kept if isinstance(content, str) and one.result() in content), None)
    row = {key: value for key, value in row.items() if key != "refused"}
    return {**row, "content": refused.result(), "refused": refused.fields()} if refused else row
