"""What a paired device is shown of a chat on the session owner: no more than this serve's own chat frames show it.

The owner sends every viewer the text the model read, local paths, a tool call's whole arguments and output, and
this computer's app calls. A device gets the events it draws (:data:`DEVICE_EVENTS`) and the fields named here: a
person's words without an attachment's path or contents (``chat_media.outward_text``), each tool call and result under
the operator view's one text rule and bounds, the rest with its secret values masked as the chat reads mask them.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from typing import Any

from agent_runtime.serve_process.gateway_verbs import ATTACHES, PLUGIN
from agent_runtime.vocabulary import (
    read_refused_call,
    OPERATOR_COMMAND_MAX, OPERATOR_PATCH_ARTIFACT_MAX, OPERATOR_TARGET_MAX, OPERATOR_TOOL_INPUT_MAX, operator_line,
    operator_text, scrub_secret_value_tree, strict_int)

__layer__ = "policy"
__all__ = ["device_event", "device_refusal", "device_result", "device_rows"]

#: An event joins only by an edit here. ``app_function.request`` never does: it carries this computer's app calls.
DEVICE_EVENTS = frozenset({
    "approval.cancelled", "approval.request", "approval.settled", "clarify.request", "clarify.settled", "error",
    "message.complete", "message.delta", "message.interim", "message.start", "prompt.suggestion",
    "reasoning.available", "reasoning.delta",
    "session.info", "session.replay_gap", "session.title", "session.updated", "session.usage", "status.update",
    "subagent.complete",
    "thinking.delta", "todo.updated", "tool.complete", "tool.generating", "tool.progress", "tool.start",
    PLUGIN + "retry_wait", PLUGIN + "spoken_sentence", PLUGIN + "tool.extra", PLUGIN + "turn.facts",
})

#: Of a tool event, beside its arguments and output. A diff, a preview or a label carries the file's own text.
_TOOL = frozenset({"tool_id", "tool_call_id", "name", "duration_s", "is_error", "todos", "revision", "admission_id",
                   "execution_generation"})
_ROW = frozenset({"row_id", "role", "content", "reasoning", "tool_calls", "tool_call_id", "tool_name", "name",
                  "timestamp", "finish_reason", "display_kind", "display_metadata", "message_id", "row_kind", "text"})
#: Of a person's row: its metadata names the attachments and the stored text too.
_SAID = frozenset({"display_text", "first_at", "interrupted", "model_only", "steering", "submission_id",
                   "submission_ids"})
_WAITING = frozenset({"admission_id", "automation", "controls", "display_kind", "execution_generation", "input_id",
                      "outcome", "sequence", "status", "steering", "text"})
_ASKED = frozenset({"choices", "command", "description", "execution_generation", "kind", "multi_select", "prompt_id",
                    "question"})
_HELPER = frozenset({"accepting_steer", "api_calls", "delegation_id", "depth", "duration_seconds", "goal",
                     "input_tokens", "last_tool", "model", "output_tokens", "parent_id", "started_at", "status",
                     "subagent_id", "tool_count"})
#: ``session.updated`` after a rewind carries a whole stored row too.
_UPDATED = frozenset({"execution_generation", "execution_state", "operation", "pending", "queue_held", "revision",
                      "running", "title"})
_INFO = frozenset({"model", "provider", "reasoning_effort", "running", "title", "usage"})
_LISTED = frozenset({"archived", "id", "last_active_at", "message_count", "model", "pinned", "preview", "resolved_id",
                     "running", "session_id", "source", "started_at", "title"})
#: Every other reply, a chat's snapshot and its replay among them.
_REPLY = frozenset({
    "admission_id", "archived", "attached", "authority_epoch", "branched_session_id", "bytes", "count", "deleted",
    "detached", "events", "execution_generation", "execution_state", "facts", "gap", "held", "info", "input_id",
    "last_sequence", "lent", "message_count", "messages", "messages_omitted", "mime", "model", "name", "next_cursor",
    "operation", "outcome", "pending", "prompts", "provider", "providers", "queue_held", "reason", "reasoning",
    "ref_text", "replay_epoch", "replayed", "resumed", "submission_id",
    "revision", "running", "scope", "sequence", "session_id", "session_ids", "sessions", "snapshot_required", "status",
    "stored_session_id", "subscription_id", "target_session_id", "title", "todo_state", "voice_stopped",
    "others", "question", "unreadable", "waited",
    "available", "found", "reset", "rows", "subagent_id", "subagents", "text", "truncated",
    "client_scope", "mission_chat_root_id", "persona_id", "persona_instance_id"})
#: Of a pick the owner asks about first, and of nothing else: the person's yes is the same pick with ``confirm``.
_CONFIRM = frozenset({"confirm", "confirm_message", "target_model"})
#: Of a model provider: never its endpoint, the name of its key, or the accounts signed in to it.
_PROVIDER = frozenset({
    "aliases", "capabilities", "featured_models", "free_tier", "free_tier_pending", "free_tier_row", "is_current",
    "is_user_defined", "limit", "models", "name", "pricing", "pricing_pending", "slug", "total_models",
    "unavailable_models", "usage_basis", "usage_basis_name", "usage_free_models", "usage_multipliers"})
_REFUSED = frozenset({"execution_generation", "field", "fields", "reason", "retryable", "revision"})
#: Why ``chat_owner.move`` moved nothing: words of its own, which the owner hands on in the detail alone.
_MOVE_REFUSED = frozenset({"chat_busy", "persona_instance_busy", "persona_instance_not_found"})
#: ``chat_settings.queue_skill.SkillsNotLoadable`` by its name, as the owner hands it on in the detail.
_SKILLS_REFUSED = "SkillsNotLoadable"
#: Never in an event, whatever carries it.
_NEVER = frozenset({"api_content", "attachments", "attachments_v1", "cwd", "display_messages", "open_requests", "path",
                    "paths"})

#: ``(tool, its arguments, its decoded result)`` -> the files the call changed and its diff's own, under the names a
#: device reads (``gateway_gate._files_of``).
FilesOf = Callable[[str, Any, Any], Mapping[str, Any]]


def _no_files(_name: str, _args: Any, _result: Any) -> Mapping[str, Any]:
    return {}


def device_event(params: Any, files_of: FilesOf = _no_files, paths: set[str] | None = None) -> dict[str, Any] | None:
    """The event as a device may see it, or None for one it may not. ``paths`` are where the chat's attachments lie as
    far as this link has been told: a person's message adds its own, a whole reply is shown without them."""

    kind = params.get("type") if isinstance(params, Mapping) else None
    if kind not in DEVICE_EVENTS:
        return None
    payload = params.get("payload")
    if not isinstance(payload, Mapping):
        return {key: value for key, value in params.items() if key != "payload"}
    # MUTATION: show the payload as it came and test_a_device_chats_and_reads_no_more_than_today sees the key.
    raw, payload = payload, _SHOWN.get(kind, dict)(payload)
    if paths is not None:
        payload = _without_paths(raw if kind == "message.start" else None, payload, paths)
    if kind == "tool.complete" and raw.get("result") is not None:
        payload |= _call_end(str(raw.get("name") or ""), raw.get("args"), raw["result"], files_of)
    payload = {key: value for key, value in payload.items() if key not in _NEVER}
    if isinstance(payload.get("pending"), list):
        payload["pending"] = _pending(payload["pending"])
    if isinstance(payload.get("info"), Mapping):
        payload["info"] = _only(payload["info"], _INFO)
    return {**params, "payload": payload}


def _without_paths(said: Mapping[str, Any] | None, shown: dict[str, Any], paths: set[str]) -> dict[str, Any]:
    """*shown* without the *paths*, or a person's own message as it is, which adds its own to them."""

    from agent_runtime.chat_media import attached_paths, outward_reply

    if said is None:
        return outward_reply(shown, paths)
    for key in ("content", "text"):
        paths |= attached_paths(said.get(key))
    return shown


def device_result(verb: str, result: Any, files_of: FilesOf = _no_files, paths: set[str] | None = None) -> dict[str, Any]:
    """A reply as a device may see it: a chat's messages and replayed events under the same rules, and ``paths`` as
    for :func:`device_event`."""

    paths = set() if paths is None else paths
    shown = _only(result, _REPLY) if isinstance(result, Mapping) else {}
    if verb == "session.mutate":
        shown |= _asked_first(result)
    if verb in ATTACHES:
        shown["path"] = result.get("path")  # the gate's name for it, never the staging path
    if isinstance(shown.get("info"), Mapping):
        shown["info"] = _only(shown["info"], _INFO)
    message = partial(_message, calls=_calls(shown.get("messages")) | _calls(shown.get("rows")), files_of=files_of,
                      paths=paths)
    for key, one in (("messages", message), ("rows", message), ("waited", _said), ("prompts", _prompt),
                     ("events", partial(device_event, files_of=files_of, paths=paths)),
                     ("subagents", _helper), ("providers", _provider)):
        if isinstance(shown.get(key), list):
            # The replay's sequence stays the owner's: a client accepts a gap in ``seq``.
            shown[key] = [row for row in map(one, shown[key]) if row is not None]
    if "question" in shown:
        shown["question"] = _masked(shown["question"])
    if "text" in shown:
        shown["text"] = _masked(shown["text"])
    if isinstance(shown.get("pending"), list):
        shown["pending"] = _pending(shown["pending"])
    if isinstance(shown.get("sessions"), list):
        shown["sessions"] = device_rows(shown["sessions"])
    return shown


def device_rows(rows: Iterable[Any]) -> list[dict[str, Any]]:
    from agent_runtime.chat_media import outward_preview

    return [{key: outward_preview(value) if key in ("preview", "title") else value
             for key, value in _only(row, _LISTED).items()} for row in rows if isinstance(row, Mapping)]


def device_refusal(error: Any) -> dict[str, Any]:
    """The owner's refusal: its code and typed reason, never its detail, which may name a path. One detail is told: why
    the skills a person picked do not load, their names and Hermes' own words."""

    error = error if isinstance(error, Mapping) else {}
    told = error.get("data") if isinstance(error.get("data"), Mapping) else {}
    data, kind, word = _only(told, _REFUSED), *str(told.get("detail")).partition(": ")[::2]
    # MUTATION: drop it and test_a_device_moves_its_own_chat_alone cannot tell why, so its person's chat never opens.
    if data.get("reason") == "plugin_rpc_failed" and kind == "ConversationOwnerError" and word in _MOVE_REFUSED:
        data["reason"] = word
    # MUTATION: drop it and test_a_bad_lend_is_refused_before_its_message_is_sent leaves a phone without the words.
    if data.get("reason") == "plugin_rpc_failed" and kind == _SKILLS_REFUSED:
        data["detail"] = f"{kind}: {word}"
    code = error.get("code")
    return {"code": code if type(code) is int else -32000, "message": str(data.get("reason") or "refused"),
            "data": data}


def _only(row: Mapping[str, Any], keys: frozenset[str]) -> dict[str, Any]:
    return {key: value for key, value in row.items() if key in keys}


def _asked_first(answer: Any) -> dict[str, Any]:
    """What a person needs to say yes to a costly pick: in its reply, or in an event once the running reply ended."""

    # MUTATION: answer {} and test_a_device_is_asked_about_a_costly_model has nothing to confirm with.
    asked = isinstance(answer, Mapping) and answer.get("status") == "confirmation_required"
    return _only(answer, _CONFIRM | {"status"}) if asked else {}


def _said(row: Mapping[str, Any]) -> dict[str, Any]:
    """A person's row: their words, and an attachment by its name alone."""

    from agent_runtime.chat_media import outward_text

    return {key: outward_text(value) if key in ("content", "display_text", "text") and value is not None else value
            for key, value in row.items()}


def _noticed(shown: dict[str, Any], line: Any) -> dict[str, Any]:
    from agent_runtime.chat_media import outward_notice

    return {key: str(_masked(outward_notice(value, line))) if key in ("content", "text") else value
            for key, value in shown.items()}


def _pending(rows: list[Any]) -> list[dict[str, Any]]:
    return [_noticed(shown, "") if shown.get("automation") else _said(shown)
            for shown in (_only(row, _WAITING) for row in rows if isinstance(row, Mapping))]


def _started(payload: Mapping[str, Any]) -> dict[str, Any]:
    line = payload.get("display_text")
    return _noticed(dict(payload), line) if payload.get("display_kind") and line else _said(payload)


def _prompt(row: Any) -> dict[str, Any] | None:
    if not isinstance(row, Mapping) or row.get("kind") not in ("approval", "clarify"):
        return None  # a password or a connection is asked of this computer alone
    return _masked(_only(row, _ASKED))


def _helper(row: Any) -> dict[str, Any] | None:
    return _masked(_only(row, _HELPER)) if isinstance(row, Mapping) else None


def _provider(row: Any) -> dict[str, Any] | None:
    # MUTATION: show the row as it came
    # and test_a_device_sends_a_file_picks_a_model_and_takes_a_message_back sees its endpoint.
    usable = isinstance(row, Mapping) and row.get("authenticated") is not False
    return _only(row, _PROVIDER) if usable else None


def _tool(payload: Mapping[str, Any]) -> dict[str, Any]:
    shown = _only(payload, _TOOL)
    if payload.get("error") and not _changes_files(payload.get("name")):
        shown["error"] = operator_line(str(payload["error"]), limit=OPERATOR_TARGET_MAX)
    if "args" in payload or "args_text" in payload:
        shown["args"] = _arguments(payload.get("args") or payload.get("args_text"))
    if payload.get("context"):
        shown["context"] = operator_line(payload["context"], limit=OPERATOR_TARGET_MAX)
    raw = next((payload[key] for key in ("result", "result_text", "summary") if payload.get(key) is not None), None)
    if raw is not None:
        shown["result_text"] = _output(payload.get("name"), raw)
    return shown


def _call_end(name: str, args: Any, raw: Any, files_of: FilesOf) -> dict[str, Any]:
    """How a finished call ended, which its shown text no longer says, and the files it changed."""

    value = _decoded(raw)
    if not isinstance(value, Mapping):
        return {}
    code = strict_int(value.get("exit_code"))
    # MUTATION: answer {} and test_a_device_is_shown_how_a_call_ended's stopped command looks finished.
    ended = {**({} if code is None else {"exit_code": code}),
             **{word: True for word in ("timed_out", "stopped") if value.get(word) is True}}
    files = dict(files_of(name, args, value))
    if "patch_artifact" in files:
        files["patch_artifact"] = operator_line(files["patch_artifact"], limit=OPERATOR_PATCH_ARTIFACT_MAX)
    return ended | files


def _calls(rows: Any) -> dict[str, Any]:
    """The arguments of each call the stored rows make, by its id: a result's own row does not repeat them."""

    return {call["id"]: _decoded((call.get("function") or {}).get("arguments"))
            for row in (rows if isinstance(rows, list) else ()) if isinstance(row, Mapping)
            for call in row.get("tool_calls") or () if isinstance(call, Mapping) and isinstance(call.get("id"), str)}


def _stored_end(row: Mapping[str, Any], calls: Mapping[str, Any], files_of: FilesOf) -> dict[str, Any]:
    """What ``tool.complete`` said of a call beside its text, off its stored row."""

    from agent.tool_guardrails import classify_tool_failure

    name, raw = str(row.get("tool_name") or row.get("name") or ""), row.get("content")
    if (told := read_refused_call(raw)) is not None:  # a page's row says it already, one of the chat's own rows not
        return {"is_error": True, "content": _output(name, told.result()), "refused": _refused(told.fields())}
    if isinstance(row.get("refused"), Mapping):
        return {"is_error": True, "refused": _refused(row["refused"])}
    return {"is_error": classify_tool_failure(name, raw)[0],
            **_call_end(name, calls.get(str(row.get("tool_call_id"))), raw, files_of)}


def _refused(why: Mapping[str, Any]) -> dict[str, Any]:
    return {**why, "text": operator_line(why.get("text"), limit=OPERATOR_TARGET_MAX)}


def _message(row: Any, calls: Mapping[str, Any], files_of: FilesOf, paths: set[str]) -> dict[str, Any] | None:
    if not isinstance(row, Mapping):
        return None
    shown, metadata = _only(row, _ROW), row.get("display_metadata")
    if isinstance(metadata, Mapping):
        # MUTATION: skip this and test_authority_compressed_chat's device reads the summary.
        if metadata.get("model_only"):
            return None
        from agent_runtime.chat_media import with_shown_text

        shown = _only(with_shown_text(row), _ROW)
    if row.get("role") == "user":
        from agent_runtime.chat_media import notice_line

        line = notice_line(row)
        # MUTATION: show its words and test_a_device_reads_a_failed_helpers_report_by_its_line_alone reads the folder.
        shown = _noticed(shown, line) if line else _said(shown)
        if isinstance(metadata, Mapping):
            shown["display_metadata"] = _said(_only(metadata, _SAID))
        return _without_paths(row, shown, paths)
    shown = _masked(shown)
    if row.get("role") == "tool" and "content" in row:
        shown["content"] = _output(row.get("tool_name") or row.get("name"), row.get("content"))
        shown |= _stored_end(row, calls, files_of)
    if isinstance(row.get("tool_calls"), list):
        shown["tool_calls"] = [_call(call) for call in row["tool_calls"] if isinstance(call, Mapping)]
    # MUTATION: return it as it is and test_a_device_reads_a_reply_that_repeats_where_a_file_lies reads the folder.
    return _without_paths(None, shown, paths)


def _call(call: Mapping[str, Any]) -> dict[str, Any]:
    function = call.get("function") if isinstance(call.get("function"), Mapping) else {}
    arguments = json.dumps(_arguments(function.get("arguments")), ensure_ascii=False)
    return {**_only(call, frozenset({"id", "type", "index", "call_id"})),
            "function": {"name": function.get("name"), "arguments": arguments}}


def _progress(payload: Mapping[str, Any]) -> dict[str, Any]:
    return {**payload, "message": operator_line(payload.get("message"), limit=OPERATOR_TARGET_MAX)}


def _masked(value: Any) -> Any:
    from agent_runtime.chat_turn import redact_persona_chat_text
    from agent_runtime.chats import redacted_chat_text

    if isinstance(value, str):
        # The first misses an assignment inside a sentence, which this serve's own replies mask.
        return redact_persona_chat_text(redacted_chat_text(value))
    if isinstance(value, Mapping):
        return {key: item if key.endswith("_id") else _masked(item) for key, item in value.items() if key not in _NEVER}
    return [_masked(item) for item in value] if isinstance(value, list) else value


def _arguments(raw: Any) -> dict[str, Any]:
    """The call's arguments, still by name: each value's text under the operator rule, the whole under its bound."""

    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    if not isinstance(raw, Mapping):
        return {}
    left, shown = OPERATOR_TOOL_INPUT_MAX, {}
    for key, value in scrub_secret_value_tree(dict(raw)).items():
        if value is None or isinstance(value, (bool, int, float)):
            shown[key] = value
            continue
        if left <= 0:
            break
        text = operator_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str))
        limit = min(left, OPERATOR_COMMAND_MAX)
        shown[key] = f"{text[:limit - 1]}…" if len(text) > limit else text
        left -= len(shown[key])
    return shown


def _decoded(raw: Any) -> Any:
    if isinstance(raw, str) and raw.lstrip().startswith("{"):
        try:
            return json.loads(raw)
        except ValueError:
            pass
    return raw


def _changes_files(name: Any) -> bool:
    from agent_runtime.chat_turn import FILE_TOOL_OPS

    return str(name) in FILE_TOOL_OPS


def _output(name: Any, raw: Any) -> str:
    from agent_runtime.turn_run import safe_operator_output, safe_operator_result

    if _changes_files(name):
        # As this serve shows it: the changed files (:func:`_call_end`), never the diff or the paths on this computer.
        # MUTATION: show it and test_a_device_is_shown_how_a_call_ended_and_opens_its_diff reads where the file lies.
        return ""
    value = _decoded(raw)
    return safe_operator_output(name if isinstance(name, str) else None, value) or safe_operator_result(value) or ""


#: How each event's payload is shown; one not here goes as it is, without :data:`_NEVER`.
_SHOWN = {
    **dict.fromkeys(("tool.start", "tool.complete"), _tool),
    **dict.fromkeys(("message.complete", "message.interim", "prompt.suggestion", "reasoning.available",
                     PLUGIN + "spoken_sentence"), _masked),
    **dict.fromkeys(("approval.request", "clarify.request"), lambda payload: _masked(_only(payload, _ASKED))),
    "message.start": _started,
    # The queue, and whether a turn runs, come in this event alone.
    # MUTATION: show the model's facts only and test_a_device_chats_and_reads_no_more_than_today sees no queue.
    "session.info": lambda payload: _only(payload, _INFO | _UPDATED),
    "session.updated": lambda payload: _only(payload, _UPDATED) | _asked_first(payload),
    "subagent.complete": lambda payload: _masked(_only(payload, _HELPER)),
    "tool.progress": _progress,
    PLUGIN + "tool.extra": lambda payload: {
        **payload, **({"refused": _refused(payload["refused"])} if isinstance(payload.get("refused"), Mapping) else {})},
}
