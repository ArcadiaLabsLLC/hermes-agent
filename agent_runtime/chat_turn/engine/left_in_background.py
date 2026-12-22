"""What a chat on the session owner said later about work one of its turns left in the background.

A call that outlives its turn's patience, an MCP server's job, a command told to report its end and a helper each come
back to their chat as an ``automation:`` admission of the owner's, whose turn says the result. Neither names the turn
that started the work, so it is found by the work's own id: a turn's stored result holds the tool result that promised
the answer. Read-only, for a sender that waits outside the chat (a messaging app, an external gateway).

A result still waiting when a person wrote is answered in that person's turn. From the same place that answer is the
one; from another, only that it was answered is told: what the other person asked is not this place's to read.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NamedTuple

__layer__ = "lanes"
__all__ = ["BackgroundAnswers", "background_answers", "promises_an_answer", "reply_text", "rows_of_the_turn",
           "started_in_background"]

_DEPTH = 6
_PROCESS_TOOLS = frozenset({"terminal", "process_manage"})
#: What ``tools.terminal_tool`` adds to the result of a foreground command it made, or left, a background one.
_HANDED_OVER = ("promoted_from_foreground", "auto_backgrounded", "yielded_to_background")
#: Told when the work's result was answered together with somebody else's message.
ELSEWHERE = "(The work left in the background has ended. Its result was answered in the agent's own chat.)"


class BackgroundAnswers(NamedTuple):
    """``said``: ``(admission id, words)`` in order; ``waiting``: whether more may come."""

    said: list[tuple[str, str]]
    waiting: bool


def reply_text(receipt: dict[str, Any]) -> str:
    """What someone outside the chat is sent for an ended turn: its words with secrets masked, else how it ended."""
    from agent_runtime.chat_turn.engine.chat_text import redact_persona_chat_text, stopped_partial_reply

    result = receipt.get("result") if isinstance(receipt.get("result"), dict) else {}
    # MUTATION: send ``final_response`` of every turn and test_a_stopped_turn_sends_only_what_the_agent_wrote reads "Operation interrupted: …".
    text = redact_persona_chat_text(stopped_partial_reply(result) if result.get("interrupted") else result.get("final_response"))
    ended = "was cut off when Hermes stopped" if receipt["status"] == "unknown" else f"ended {receipt.get('outcome')}"
    return text if text.strip() else f"(no reply: the turn {ended})"


def promises_an_answer(result: Any) -> bool:
    """Whether the ended turn's ``result`` left work behind that reports to its chat."""
    return bool(_left_behind(result))


def background_answers(profile_home: Path, admission_id: str, *, mine: str) -> BackgroundAnswers:
    """What the chat has said since about the work the ended turn ``admission_id`` left behind, and the work those
    answers left in turn. ``mine`` starts the author id of every message sent from where the answers go."""
    from agent_runtime.upstream_doors import session_db_read_all
    from persistence_assembly import open_persistence_reader

    said: dict[str, str] = {}
    with open_persistence_reader(profile_home) as db:
        def result_of(admission: str) -> Any:
            settled = db.admissions.settled_result(admission_id=admission)
            return ((settled.result if settled is not None else None) or {}).get("result")

        started = db.admissions.get(admission_id=admission_id)
        left = _left_behind(result_of(admission_id)) if started is not None else set()
        later = [db.admissions.get(admission_id=each) for (each,) in session_db_read_all(db, (
            "SELECT admission_id FROM session_admissions WHERE target_session_id=? AND seq>? ORDER BY seq"),
            (started.target_session_id, started.seq))] if left else []
        for row in later:
            if row is None or not row.principal_id.startswith("automation:"):
                continue
            told, ended = _tells(row, left)
            # One the next result took in with its own: that later turn says both.
            if not told or (row.status, row.outcome) == ("terminal", "cancelled"):
                continue
            if row.status in ("queued", "started"):
                break
            # What waited together ran as one turn, its answer kept by each: said under the first.
            turn = [each for each in later if each is not None and each.generation == row.generation]
            result = result_of(row.admission_id)
            # MUTATION: keep what ended waiting and test_a_background_answer's note is never done.
            left = (left - ended) | _left_behind(result)
            words = isinstance(result, dict) and str(result.get("final_response") or "").strip()
            if not words and (row.status, row.outcome) == ("terminal", "completed"):
                continue  # noted in the chat, or answered with silence
            authors = [_author(each) for each in turn if not each.principal_id.startswith("automation:")]
            # MUTATION: send the words whoever wrote and test_a_result_answered_with_a_message's tells it twice.
            if any(author.startswith(mine) for author in authors):
                continue  # the answer to that message is this one
            said[turn[0].admission_id] = ELSEWHERE if authors else reply_text(
                {"status": row.status, "outcome": row.outcome, "result": result})
    return BackgroundAnswers(list(said.items()), bool(left))


def _author(row: Any) -> str:
    """The author id the message was sent under."""
    author = next((held["turn_author"] for held in row.payload.values()
                   if isinstance(held, dict) and isinstance(held.get("turn_author"), dict)), {})
    return str(author.get("id") or "")


def _tells(row: Any, left: set[str]) -> tuple[set[str], set[str]]:
    """Which of the work in ``left`` the automatic message ``row`` tells of, and which of it is then over."""

    held = row.payload.get("local_automation_v1") or (row.payload.get("native_text_v1") or {}).get("automation") or {}
    told, ended = set(), set()
    for raw in {row.request_id, *(held.get("identities") or ())}:
        try:
            kind, work, *rest = json.loads(raw)
        except (TypeError, ValueError):
            continue
        if str(work).startswith("mcp_job:"):  # a digest: the job is named in the words
            work = next((job for job in left if job.startswith("job:") and job[4:] in str(row.payload.get("text"))), "")
        if work in left:
            told.add(work)
            if kind == "completion" or (kind == "async_delegation" and rest == [""]):
                ended.add(work)
    return told, ended


def rows_of_the_turn(result: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows an ended turn wrote; of a chat compressed meanwhile, whose result holds the earlier turns too, those after
    the last user row."""

    rows = [row for row in result.get("messages") or () if isinstance(row, dict)]
    if result.get("_messages_are_turn_suffix"):
        return rows
    return rows[max((at for at, row in enumerate(rows) if row.get("role") == "user"), default=-1) + 1:]


def started_in_background(result: dict[str, Any]) -> dict[str, bool]:
    """The ids of the work a turn started in the background -> whether its end is told to the chat."""

    rows = rows_of_the_turn(result)
    asked = {call.get("id") for row in rows for call in row.get("tool_calls") or () if _asks_for_background(call)}
    commands, others = set(), []
    for row in rows:
        if row.get("role") != "tool" or row.get("name") not in _PROCESS_TOOLS:
            others.append(row)
            continue
        try:
            said = json.loads(row.get("content"))
        except (TypeError, ValueError):
            continue
        # MUTATION: count every result with a session_id and what a command printed of an older job is started again.
        if row["name"] == "terminal" and isinstance(said, dict) and said.get("session_id") and (
                row.get("tool_call_id") in asked or any(mark in said or mark == said.get("status") for mark in _HANDED_OVER)):
            commands.add(str(said["session_id"]))
    told = _left_behind({"messages": rows})
    return {**dict.fromkeys(_left_behind({"messages": others}), True), **{each: each in told for each in commands}}


def _asks_for_background(call: dict[str, Any]) -> bool:
    try:
        return json.loads((call.get("function") or {}).get("arguments") or "{}").get("background") is True
    except (AttributeError, TypeError, ValueError):
        return False


def _left_behind(result: Any) -> set[str]:
    """The ids of the work a turn's tool results say will report back."""

    found: set[str] = set()
    for message in (result.get("messages") if isinstance(result, dict) else None) or ():
        if isinstance(message, dict) and message.get("role") == "tool":
            _walk(message.get("content"), found, _DEPTH)
    return found


def _walk(node: Any, found: set[str], depth: int) -> None:
    from agent_runtime.long_tool_calls import mcp_job_wake

    if depth < 0:
        return
    if isinstance(node, str) and "{" in node:  # a server's own JSON, as text inside the result
        try:
            node = json.loads(node[node.index("{"):node.rindex("}") + 1])
        except ValueError:
            return
    if isinstance(node, dict):
        if node.get("status") == "running_in_background" and node.get("handle"):
            found.add(f"tool_call:{node['handle']}")
        if node.get("notify_on_complete") is True and node.get("session_id"):
            found.add(str(node["session_id"]))
        if node.get("status") == "dispatched" and node.get("delegation_id"):
            found.update(str(unit["delegation_id"]) for unit in node.get("units") or [node])
        found.update(f"job:{job['job_id']}" for _key, job in mcp_job_wake.running_jobs(node))
        node = list(node.values())
    for each in node if isinstance(node, list) else ():
        _walk(each, found, depth - 1)
