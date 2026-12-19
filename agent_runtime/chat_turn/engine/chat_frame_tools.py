"""A chat turn's tool elements: the started and finished tool frames and the pairing of a finish with its start."""

from __future__ import annotations

import re
import time
from agent_runtime.vocabulary import now_iso_micro
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token, safe_block, safe_int, safe_text
from agent_runtime.chat_turn.engine.tool_call_outcome import carried_tool_outcome

__layer__ = "stores"
__all__ = ["ChatFrameToolElements"]


class ChatFrameToolElements:
    """The tool-element part of ``ChatProtocolV2Emitter``: one element per tool call, started then settled."""

    def _tool_started(self, payload: dict[str, object]) -> None:
        seq = self._next_sequence()
        self._tool_count += 1
        name = _tool_name_from_progress(payload)
        command = safe_text(payload.get("command_full"), limit=_STREAM_TEXT_LIMIT) or safe_text(
            payload.get("command_label"), limit=_STREAM_TEXT_LIMIT
        )
        tool = {
            "turn_id": self.turn_id,
            "seq": seq,
            "id": f"{self.turn_id}_tool_{self._tool_count}",
            "kind": "tool",
            "name": name,
            "state": "started",
            "args": safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT),
            "command": command,
            "status": safe_text(payload.get("status"), limit=_STREAM_TEXT_LIMIT),
            "summary": safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT),
        }
        # Generic input record (already scrubbed/bounded at the progress sink).
        # Block-preserving: key-per-line structure is the rendering contract.
        tool_input = safe_block(payload.get("tool_input"), limit=1200)
        if tool_input:
            tool["tool_input"] = tool_input
        # The runner's call id (the identity `_match_started_tool` prefers) and
        # the foreground deadline the call runs under; `started_mono` is this
        # process's clock for elapsed/duration and never leaves it.
        call_id = safe_assignment_token(payload.get("tool_call_id"))
        if call_id:
            tool["tool_call_id"] = call_id
        timeout_seconds = safe_int(payload.get("timeout_seconds"))
        if timeout_seconds is not None:
            tool["timeout_seconds"] = timeout_seconds
        tool["started_mono"] = time.monotonic()
        self.elements.append(tool)
        self._active_tools.setdefault(name, []).append(tool)
        self._emit_chat_frame(
            {
                "type": "tool.started",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "seq": tool["seq"],
                "id": tool["id"],
                "name": name,
                "args": safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT),
                "command": command,
                "tool_input": tool.get("tool_input"),
                "tool_call_id": tool.get("tool_call_id"),
                "timeout_seconds": tool.get("timeout_seconds"),
            }
        )
        if self._heartbeat is not None:
            self._heartbeat.ensure_running()

    def _match_started_tool(self, name: str, payload: dict[str, object]) -> dict[str, object] | None:
        """Which STARTED element this finished event belongs to.

        Measured defect (turn-efficiency plan bucket f, Stage 6): two tools of
        the same name started concurrently and this matched by NAME alone, then
        `pop()`ed — LIFO. So finish-A landed on the element started SECOND and
        finish-B on the element started first, and because a finished payload's
        `tool_input` overrides the started one, the elements came out crossed:
        `[0]`'s summary naming one skill while its `tool_input` named the other,
        and `[1]` the reverse. Two `skill_view` calls, two `read_file` calls and
        two more `read_file` calls all landed that way in one live turn record.

        The plan said "key by tool-call id". **There is no tool-call id here**:
        the runner's progress contract is `(event, tool_name, invocation,
        result)` (`agent_runtime/chat_turn/engine/profile_runner/progress.py`
        `_progress_payload_from_callback`) and carries no identifier at all. The
        identity that DOES reach both events is the invocation itself — rendered
        to the `tool_input` block for most tools, and to `command_full` /
        `command_label` for the terminal class, whose `tool_input` is
        deliberately suppressed against the event cap. So the match is on those,
        in that order.

        The fallback when neither side carries an identity is FIFO, not the old
        LIFO: concurrent starts of one tool finish in start order often enough
        that arrival order is the better guess, and it is the guess that was
        measurably wrong before.
        """
        pending = self._active_tools.get(name) or []
        if not pending:
            return None
        call_id = safe_assignment_token(payload.get("tool_call_id"))
        if call_id:
            for index, candidate in enumerate(pending):
                if candidate.get("tool_call_id") == call_id:
                    return pending.pop(index)
        finished_command = safe_text(payload.get("command_full"), limit=_STREAM_TEXT_LIMIT) or safe_text(
            payload.get("command_label"), limit=_STREAM_TEXT_LIMIT
        )
        identities = (
            ("tool_input", safe_block(payload.get("tool_input"), limit=1200)),
            ("command", finished_command),
        )
        for field, value in identities:
            if not value:
                continue
            for index, candidate in enumerate(pending):
                if candidate.get(field) == value:
                    return pending.pop(index)
        return pending.pop(0)

    def _tool_finished(self, payload: dict[str, object]) -> None:
        name = _tool_name_from_progress(payload)
        tool = self._match_started_tool(name, payload)
        if tool is None:
            seq = self._next_sequence()
            self._tool_count += 1
            tool = {
                "turn_id": self.turn_id,
                "seq": seq,
                "id": f"{self.turn_id}_tool_{self._tool_count}",
                "kind": "tool",
                "name": name,
            }
            self.elements.append(tool)
        tool["state"] = "finished"
        tool["settled_at"] = now_iso_micro()
        # A settled element must not keep saying "Started tool <name>: …"
        # (RT-TOOL-ROW-SAYS-STARTED): `args` keeps what the call was ABOUT —
        # the started line minus its lead-in — and `summary` takes the
        # finished payload's own line ("Finished tool <name>: passed in <n>ms"),
        # falling back to that same lead-in-free text when the finish has none.
        settled_args = _without_started_lead_in(tool.get("args"))
        if settled_args is not None:
            tool["args"] = settled_args
        finished_summary = safe_text(payload.get("summary"), limit=_STREAM_TEXT_LIMIT)
        settled_summary = finished_summary or _without_started_lead_in(tool.get("summary"))
        if settled_summary is not None:
            tool["summary"] = settled_summary
        tool["status"] = safe_text(payload.get("status"), limit=_STREAM_TEXT_LIMIT) or "ok"
        tool["duration_ms"] = payload.get("duration_ms")
        started = tool.get("started_mono")
        if tool["duration_ms"] is None and isinstance(started, float):
            # The `run.tool.finished` lane carries no duration (upstream's
            # completion callback has none to give); this process timed the call.
            tool["duration_ms"] = int(max(0.0, time.monotonic() - started) * 1000)
        tool.update(carried_tool_outcome(payload))
        files = payload.get("changed_files") or payload.get("files_touched") or []
        if isinstance(files, list):
            tool["files"] = [safe_assignment_text(item, limit=240) for item in files if safe_assignment_text(item, limit=240)]
        # Carry-through started command if the finished payload omits it.
        command = (
            safe_text(payload.get("command_full"), limit=_STREAM_TEXT_LIMIT)
            or safe_text(payload.get("command_label"), limit=_STREAM_TEXT_LIMIT)
            or tool.get("command")
        )
        if command:
            tool["command"] = command
        detail = safe_text(payload.get("detail"), limit=_STREAM_TEXT_LIMIT)
        if detail:
            tool["detail"] = detail
        output = safe_text(payload.get("output"), limit=8000)
        if output:
            tool["output"] = output
        exit_code = safe_int(payload.get("exit_code"))
        if exit_code is not None:
            tool["exit_code"] = exit_code
        # T7: the todo tool's structured checklist rides the finished event so the
        # operator console can render it (the store is otherwise in-memory only).
        # Producer-bounded already (profile_runner `_todo_state_payload`); the
        # turn-store re-bounds it in `_safe_elements`.
        # T9d: carry an explicit EMPTY list too (`isinstance(...)`, not
        # `and todo_state`) — a cleared checklist emits `todo_state: []`, which the
        # launcher resolver distinguishes from absence to clear the panel. A
        # non-todo tool never carries the key (the producer returns None for it).
        todo_state = payload.get("todo_state")
        if isinstance(todo_state, list):
            tool["todo_state"] = todo_state
        # Hermes' own count of that checklist, sink-bounded (RT-FU-A-SAVED-AGENT-PLAN-CARRIES-HERMES-OWN-COUNT):
        # the turn store saves it from this element, so the live frame and a reopened chat show one count.
        plan_progress = payload.get("plan_progress")
        if isinstance(plan_progress, dict):
            tool["plan_progress"] = plan_progress
        # Generic input/result record (scrubbed/bounded at the progress sink;
        # block-preserving). Input carries through from the started element when
        # the finished payload omits it, mirroring the command carry-through.
        tool_input = safe_block(payload.get("tool_input"), limit=1200) or tool.get("tool_input")
        if tool_input:
            tool["tool_input"] = tool_input
        # The result half of that record. Only the FINISHED payload carries it,
        # so there is nothing to carry through. Same grade as the turn store's
        # `_tool_fields` (1800 sits above the progress sink's ceiling plus its
        # truncation marker, so this never re-cuts what the sink kept). The
        # frame below always NAMED `tool_result`; nothing set it, so every MCP
        # card read null (events.81417412 line 17588 carries one).
        tool_result = safe_block(payload.get("tool_result"), limit=1800)
        if tool_result:
            tool["tool_result"] = tool_result
        # Patch observability: the local diff artifact's path (same
        # `safe_text` grade `command` rides — paths survive it) plus the
        # +/− counts and the grammar. Scrubbed and bounded at the progress sink;
        # this is the live-turn carrier of the same four fields the snapshot
        # lane carries, so a streaming tile and a reloaded one agree.
        patch_artifact = safe_text(payload.get("patch_artifact"), limit=500)
        if patch_artifact:
            tool["patch_artifact"] = patch_artifact
        for count_key in ("patch_adds", "patch_dels"):
            count = payload.get(count_key)
            if isinstance(count, int) and not isinstance(count, bool):
                tool[count_key] = count
        patch_mode = safe_text(payload.get("patch_mode"), limit=20)
        if patch_mode:
            tool["patch_mode"] = patch_mode
        self._emit_chat_frame(
            {
                "type": "tool.finished",
                "protocol_version": 2,
                "turn_id": self.turn_id,
                "seq": tool["seq"],
                "id": tool["id"],
                "name": name,
                "status": tool["status"],
                "outcome": tool.get("outcome"),
                "timed_out": bool(tool.get("timed_out")),
                "tool_call_id": tool.get("tool_call_id"),
                "duration_ms": tool.get("duration_ms"),
                "files": tool.get("files") or [],
                "command": tool.get("command"),
                "detail": tool.get("detail"),
                "output": tool.get("output"),
                "exit_code": tool.get("exit_code"),
                "tool_input": tool.get("tool_input"),
                "tool_result": tool.get("tool_result"),
                **({"todo_state": tool["todo_state"]} if "todo_state" in tool else {}),
                **({"plan_progress": tool["plan_progress"]} if "plan_progress" in tool else {}),
                # Absent-when-absent, like todo_state: a non-patch tool never
                # carries these keys at all, so the launcher's "no affordance"
                # branch is reached by absence rather than by a null sentinel.
                **{
                    key: tool[key]
                    for key in ("patch_artifact", "patch_adds", "patch_dels", "patch_mode")
                    if key in tool
                },
            }
        )


#: The mission-chat stream's one-line text bound (``safe_text``'s limit on this lane).
_STREAM_TEXT_LIMIT = 800

#: The started progress line's lead-in (`agent_runtime.chat_turn.engine.profile_runner.tool_payloads._tool_started_payload`:
#: "Started tool <name>" then ": <target>" when there is one).
_STARTED_LEAD_IN = re.compile(r"^\s*Started tool\b[^:]*:?\s*")


def _without_started_lead_in(text: object) -> str | None:
    """``text`` minus a "Started tool <name>: " lead-in; ``None`` when it carried none."""
    if not isinstance(text, str) or not _STARTED_LEAD_IN.match(text):
        return None
    return _STARTED_LEAD_IN.sub("", text, count=1)


def _tool_name_from_progress(payload: dict[str, object]) -> str:
    return safe_assignment_token(payload.get("tool_name") or payload.get("tool")) or "tool"
