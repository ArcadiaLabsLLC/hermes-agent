"""The progress payload sanitizer: one table of field rules that admits, scrubs or refuses each progress payload field."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from functools import partial
from typing import Any, Callable
import re

from agent_runtime.vocabulary import (
    REDACTED_SECRET_LINE,
    has_secret_value,
    safe_file_labels,
    scrub_display_text,
    scrub_secret_values,
)
from agent_runtime.chat_turn import safe_todo_state, safe_plan_progress
from agent_runtime.store import redaction_observe_enabled

__layer__ = "lanes"

__all__ = ["safe_operator_path_list", "safe_progress_payload", "typed_outcome"]

# Bounds for the operator-detail fields (event payload cap is 4096 bytes).
_OPERATOR_COMMAND_FULL_MAX = 500
_OPERATOR_TARGET_MAX = 300
_OPERATOR_OUTPUT_TAIL_MAX = 1200
_OPERATOR_PATHS_MAX = 12
_OPERATOR_DISPATCH_TARGET_MAX = 120
_OPERATOR_DISPATCH_ORDER_MAX = 1500
# The patch diff artifact's path: same bound as `command_full`, the other path-bearing operator field.
_OPERATOR_PATCH_ARTIFACT_MAX = 500
# Producer bounds are 1000/1600 (profile_runner) plus a one-line truncation
# marker; these re-scrub bounds sit just above so the marker itself is never
# re-truncated into garbage.
_OPERATOR_TOOL_INPUT_MAX = 1100
_OPERATOR_TOOL_RESULT_MAX = 1700

# The tool-call record's typed admission (see ``_PROGRESS_FIELD_RULES``).
#: ``outcome`` words: ``profile_runner.tool_payloads._outcome_fields``' status
#: pair plus its ``TOOL_OUTCOME_TIMED_OUT`` and ``TOOL_OUTCOME_STOPPED``.
_TOOL_CALL_OUTCOMES = frozenset({"passed", "failed", "timed_out", "stopped"})
_TOOL_CALL_ID_RE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def _observe_text(value: str, *, limit: int) -> str:
    lines = [
        REDACTED_SECRET_LINE if has_secret_value(line) else line
        for line in str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    text = "\n".join(lines).strip()
    if len(text) > limit:
        return f"{text[: max(0, limit - 1)]}…"
    return text


def _safe_operator_line(value: str, *, limit: int) -> str | None:
    """One-line operator-console text: paths allowed, secret VALUES scrubbed, bounded."""

    text = scrub_secret_values(" ".join(value.strip().split()))
    if not text:
        return None
    return f"{text[: limit - 1]}…" if len(text) > limit else text


def _safe_dispatch_order(value: str) -> str | None:
    """Redaction boundary for the full agent-to-agent order: every line's secret
    VALUES scrubbed in place, newline structure intact (never whitespace-
    collapsed), bounded at ``_OPERATOR_DISPATCH_ORDER_MAX``. Consistent with the
    profile-runner scrub that produces the field; idempotent when re-applied.
    """

    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    order = "\n".join(scrub_secret_values(line) for line in text.split("\n")).strip()
    if not order:
        return None
    if len(order) > _OPERATOR_DISPATCH_ORDER_MAX:
        order = f"{order[: _OPERATOR_DISPATCH_ORDER_MAX - 1]}…"
    return order


def _safe_operator_output_tail(value: str) -> str | None:
    """Bounded output tail with line structure kept and secret lines redacted.

    The 4KB event payload cap is the hard ceiling; this keeps the newest
    ~1.2KB, which is the part of a command's output the operator acts on.
    """

    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    text = "\n".join(scrub_secret_values(line) for line in text.split("\n"))
    if len(text) > _OPERATOR_OUTPUT_TAIL_MAX:
        text = f"…(earlier output truncated)…\n{text[-_OPERATOR_OUTPUT_TAIL_MAX:]}"
    return text


def _safe_operator_block_head(value: str, *, limit: int) -> str | None:
    """Bounded HEAD of a key-per-line tool input/result block, line structure
    kept and every line value-scrubbed (``redaction.scrub_secret_values``).
    Head-biased (unlike the output tail): the leading keys are what the operator
    reads first. A secret VALUE is replaced where it stands; a line is never
    blanked for a word in it (2026-10-02: "no access token" in an auth refusal's
    prose blanked the whole result at this boundary)."""

    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    text = "\n".join(scrub_secret_values(line) for line in text.split("\n")).strip()
    if not text:
        return None
    if len(text) > limit:
        text = f"{text[:limit]}\n…(rest truncated)…"
    return text


def safe_operator_path_list(value: list[Any]) -> list[str]:
    """Operator-grade changed-path list: RELATIVE paths only, bounded."""

    paths: list[str] = []
    for item in value:
        text = scrub_secret_values(" ".join(str(item or "").strip().split()).replace("\\", "/"))
        if not text:
            continue
        if re.match(r"^([A-Za-z]:/|//|/|~)", text):
            continue
        if len(text) > 200:
            text = f"…{text[-199:]}"
        if text not in paths:
            paths.append(text)
        if len(paths) >= _OPERATOR_PATHS_MAX:
            break
    return paths


def _safe_file_labels(value: list[Any]) -> list[str]:
    return safe_file_labels(value)[:12]


def _safe_token_labels(value: list[Any]) -> list[str]:
    labels: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if not text or has_secret_value(text):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", text):
            continue
        labels.append(text)
    return labels[:12]


# ── The redaction boundary: one table of key -> rule, read by one judge ───────
#
# Every progress payload a sink stores or forwards passes ``safe_progress_payload``.
# Each key is judged on its own into a typed ``_FieldVerdict`` (what survives, and
# why anything did not); the verdicts are then rendered. Observe mode is a
# rendering choice over the SAME verdicts: a refused value is kept as a redacted
# copy and every refusal or secret scrub is named under ``would_redact``.


class _Fate(Enum):
    """What the boundary did with one payload field."""

    #: Admitted as its rule shaped it; observe mode records nothing.
    KEPT = "kept"
    #: Admitted after the value redactor ran; observe mode names the field when the
    #: original carried a secret value.
    SCRUBBED = "scrubbed"
    #: Not admitted. Strict mode drops it; observe mode keeps a redacted copy and
    #: names the field.
    REFUSED = "refused"
    #: Not admitted, and observe mode keeps no copy either.
    DROPPED = "dropped"


@dataclass(frozen=True)
class _FieldVerdict:
    """One field's outcome: the admitted value (KEPT/SCRUBBED), the raw one, and the reason."""

    key: str
    fate: _Fate
    reason: str
    original: Any
    admitted: Any = None
    observe_limit: int | None = None

    def would_redact(self) -> bool:
        if self.fate is _Fate.REFUSED:
            return True
        return self.fate is _Fate.SCRUBBED and has_secret_value(str(self.original))

    def observed_copy(self) -> Any:
        if self.observe_limit is None:
            return _observe_value(self.original)
        return _observe_text(self.original, limit=self.observe_limit)


@dataclass(frozen=True)
class _FieldRule:
    """How one key is admitted. ``shape`` returns the admitted value, or ``None`` to refuse.

    A value whose type is not in ``accepts`` is not this rule's: it takes the
    plain-scalar rule every other allowlisted key takes.
    """

    reason: str
    shape: Callable[[Any], Any]
    accepts: type | tuple[type, ...] = object
    admitted: _Fate = _Fate.SCRUBBED
    refused: _Fate = _Fate.DROPPED
    observe_limit: int | None = None

    def judge(self, key: str, value: Any) -> _FieldVerdict:
        shaped = self.shape(value)
        if shaped is None:
            return _FieldVerdict(key, self.refused, self.reason, value, observe_limit=self.observe_limit)
        return _FieldVerdict(key, self.admitted, self.reason, value, admitted=shaped)


def _typed(check: Callable[[Any], bool]) -> _FieldRule:
    """A typed tool-call field: admitted verbatim when its check passes, never coerced."""

    return _FieldRule("tool_call_field", lambda value: value if check(value) else None,
                      admitted=_Fate.KEPT, refused=_Fate.REFUSED)


def _typed_tool_call_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and _TOOL_CALL_ID_RE.fullmatch(value) is not None
        and not has_secret_value(value)
    )


def typed_outcome(value: Any) -> bool:
    return isinstance(value, str) and value in _TOOL_CALL_OUTCOMES


def _typed_timed_out(value: Any) -> bool:
    return value is True


def _typed_count(value: Any) -> bool:
    return type(value) is int and value >= 0


def _collapsed(value: str) -> str:
    return " ".join(value.strip().split())


def _dispatch_target(value: str) -> str | None:
    text = _collapsed(value)
    return scrub_secret_values(text)[:_OPERATOR_DISPATCH_TARGET_MAX] if text else None


def _skill_name(value: str) -> str | None:
    text = scrub_secret_values(_collapsed(value))
    return text if text and len(text) <= 120 else None


def _reasoning_summary(value: str) -> str | None:
    text = scrub_display_text(_collapsed(value))
    if not text:
        return None
    return f"{text[:497]}…" if len(text) > 500 else text


def _command_label(value: str) -> str | None:
    text = scrub_display_text(_collapsed(value.replace("\\", "/")))
    if not text:
        return None
    return f"{text[:237]}..." if len(text) > 240 else text


def _safe_plan(value: Any) -> list[dict[str, str]] | None:
    """The plan checklist the sink admits: the saved-turn shape, secret values scrubbed.

    ``safe_todo_state`` gives the bounded ``{id, content, status, parent?}`` list (or
    ``None`` for a non-list); every text field is then value-scrubbed the way the
    sink's other operator lines are, and bounded again so the result IS what the
    saved turn re-derives from it (scrubbing is deterministic, so a parent still
    names its item)."""

    plan = safe_todo_state(value)
    if plan is None:
        return None
    scrubbed = [{field: scrub_secret_values(text) if field != "status" else text
                 for field, text in item.items()} for item in plan]
    return safe_todo_state(scrubbed)


def _safe_plan_count(value: Any) -> dict[str, Any] | None:
    """The plan count the sink admits: the saved-turn shape, the current step's text value-scrubbed as the
    checklist's is, so the count names the step the scrubbed list shows."""

    count = safe_plan_progress(value)
    if count is None or count["current"] is None:
        return count
    return safe_plan_progress({**count, "current": scrub_secret_values(count["current"])})


def _operator_line(limit: int) -> Callable[[str], str | None]:
    return lambda value: _safe_operator_line(value, limit=limit)


def _non_empty(shape: Callable[[Any], Any]) -> Callable[[Any], Any]:
    """An arm that admits only a non-empty shaped value."""

    return lambda value: shape(value) or None


#: Allowlisted keys with no rule of their own: a string is display-scrubbed
#: (``scrub_display_text``), a number, bool or ``None`` passes, anything else drops.
_PLAIN_PROGRESS_KEYS = frozenset({
    "type", "event_id", "phase", "severity", "step", "state", "tool", "tool_name", "status",
    "summary", "detail", "elapsed_seconds", "duration_ms", "api_calls", "iteration",
    "max_iterations", "compact_count", "exit_code", "total_tokens", "proof_id", "stage_id",
    "proof_count", "decision_type", "validation_status", "error_class", "next_expected",
    "repo_label", "context_loaded", "patch_summary", "code_summary", "file_summary",
    "files_touched", "tool_call_count",
    "read_search_count", "patch_count", "test_count", "loop_warning",
    "has_patch_progress", "has_test_progress", "has_proof_progress",
    "envelope_id", "decision_count", "continuation_count", "model_invocation_count",
    "close_reason", "next_action_before", "next_action_after", "proof_ids_added_count",
    "incident_ids_opened_count", "session_id_present", "api_calls_total",
    "input_tokens_total", "output_tokens_total", "total_tokens_total", "tool_turns_total",
    "would_continue", "watchdog_warnings",
    "autonomy_packet_id", "context_receipt_id", "selected_skill_count",
    "assignment_id", "persona_instance_id", "assignment_kind",
    "rejected_skill_count", "read_search_limit", "proof_retry_limit",
    "proof_command_limit", "skill_load_limit", "context_event_count",
    "context_proof_count", "context_incident_count", "context_size_estimate",
    "proof_intent", "environment_fingerprint", "environment_fingerprint_status",
    "self_heal_applied", "failed_proof_reused",
    "failed_proof_ignored", "dev_read_search_after_failed_proof", "timing_key",
    # Patch observability: beside the ``patch_artifact`` PATH (its own rule), the
    # +/− line counts and which patch grammar was used. Never the diff CONTENT —
    # the body stays on the machine that produced it and is read locally at view
    # time, which is the whole reason the path is what travels.
    "patch_adds", "patch_dels", "patch_mode",
})

#: The keys with a rule of their own. A rule's type guard failing hands the value
#: to the plain-scalar rule above, exactly as an unruled key.
_PROGRESS_FIELD_RULES: dict[str, _FieldRule] = {
    "changed_files": _FieldRule("changed_files", _non_empty(_safe_file_labels), list, _Fate.KEPT),
    "last_failed_proof_ids": _FieldRule(
        "last_failed_proof_ids", _non_empty(_safe_token_labels), list, _Fate.KEPT
    ),
    "reasoning_summary": _FieldRule("reasoning_summary", _reasoning_summary, str),
    # The Telegram-safe command field: path-stripped (display grade).
    "command_label": _FieldRule("command_label", _command_label, str),
    # Operator-console detail lane (Mission Control only). These carry real
    # commands, tool targets, changed paths, and bounded output tails so a goal run
    # reads as streamed work, not turn overviews. Secrets are scrubbed per-line;
    # sizes are bounded to respect the 4KB event payload cap.
    "command_full": _FieldRule(
        "operator_command", _operator_line(_OPERATOR_COMMAND_FULL_MAX), str,
        _Fate.KEPT, _Fate.REFUSED, _OPERATOR_COMMAND_FULL_MAX,
    ),
    "output": _FieldRule("output", _non_empty(_safe_operator_output_tail), str, _Fate.KEPT),
    "target_label": _FieldRule(
        "operator_target", _operator_line(_OPERATOR_TARGET_MAX), str,
        _Fate.KEPT, _Fate.REFUSED, _OPERATOR_TARGET_MAX,
    ),
    "changed_paths": _FieldRule("changed_paths", _non_empty(safe_operator_path_list), list, _Fate.KEPT),
    "skill_name": _FieldRule("skill_name", _skill_name, str, refused=_Fate.REFUSED, observe_limit=120),
    # First-class agent-to-agent dispatch (agent_chat_send): the target persona and
    # the FULL order, so the operator console shows exactly what each teammate was
    # told without parsing the 90-char-excerpted target_label prose.
    "dispatch_target": _FieldRule("dispatch_target", _dispatch_target, str),
    "dispatch_order": _FieldRule(
        "dispatch_order", _safe_dispatch_order, str,
        refused=_Fate.REFUSED, observe_limit=_OPERATOR_DISPATCH_ORDER_MAX,
    ),
    # The patch diff artifact's path. It IS a path, so it needs the operator-line
    # grade (paths kept whole, secret values scrubbed) — the plain-scalar rule
    # shortens an absolute path to its name, which is right for an undeclared
    # string and wrong for this one.
    "patch_artifact": _FieldRule(
        "patch_artifact", _operator_line(_OPERATOR_PATCH_ARTIFACT_MAX), str,
        _Fate.KEPT, _Fate.REFUSED, _OPERATOR_PATCH_ARTIFACT_MAX,
    ),
    # Generic tool-call input/result record for tools with no dedicated field
    # (non-terminal, non-dev-work): a bounded key-per-line rendering of the raw
    # invocation and result, produced by profile_runner._attach_tool_io. This is
    # what lets the operator console expand ANY tool row instead of showing
    # "no input or result detail was emitted".
    "tool_input": _FieldRule(
        "tool_input", partial(_safe_operator_block_head, limit=_OPERATOR_TOOL_INPUT_MAX), str, _Fate.KEPT
    ),
    "tool_result": _FieldRule(
        "tool_result", partial(_safe_operator_block_head, limit=_OPERATOR_TOOL_RESULT_MAX), str, _Fate.KEPT
    ),
    # The finished-call record a ``run.tool.*`` pair carries: the call id that pairs
    # started with finished, the verdict, and the terminal deadline. Each is admitted
    # only through its typed check — dropped (strict) or kept with a ``would_redact``
    # marker (observe), never coerced.
    "tool_call_id": _typed(_typed_tool_call_id),
    "outcome": _typed(typed_outcome),
    "timed_out": _typed(_typed_timed_out),
    "timeout_seconds": _typed(_typed_count),
    # Not tool-call fields: the turn's reasoning counts (h-think-tokens), the same
    # non-negative int shape, so the same check.
    "reasoning_tokens": _typed(_typed_count),
    "reasoning_ms": _typed(_typed_count),
    # The plan tool's checklist (RT-SERVE-CHAT-DROPS-THE-PLAN-WRITE): the bounded
    # ``{id, content, status, parent?}`` list ``tool_payloads._todo_state_payload``
    # puts on a todo ``run.tool.finished``. Admitted ONLY through the saved-turn
    # bound ``mission_chat_turns.safe_todo_state`` (item cap, per-field text cap,
    # status words, parent only when it names a kept item) — never a free-form
    # value — so the live element and the saved turn see the same shape.
    "todo_state": _FieldRule("todo_state", _safe_plan, refused=_Fate.REFUSED),
    # Hermes' own count of that checklist (RT-FU-A-SAVED-AGENT-PLAN-CARRIES-HERMES-OWN-COUNT):
    # ``tool_payloads.todo_plan_progress``, admitted only through the saved-turn bound
    # ``mission_chat_turns.safe_plan_progress``, its step text scrubbed like the list's.
    "plan_progress": _FieldRule("plan_progress", _safe_plan_count, refused=_Fate.REFUSED),
}

#: The whole allowlist: a key in neither set is refused (``unsupported_progress_key``).
_SAFE_PROGRESS_KEYS = _PLAIN_PROGRESS_KEYS | frozenset(_PROGRESS_FIELD_RULES)

_UNSUPPORTED = _FieldRule("unsupported_progress_key", lambda value: None, refused=_Fate.REFUSED)


def _judge_plain(key: str, value: Any) -> _FieldVerdict:
    if isinstance(value, str):
        return _FieldVerdict(key, _Fate.SCRUBBED, "scalar_progress_value", value, scrub_display_text(value))
    if isinstance(value, (int, float, bool)) or value is None:
        return _FieldVerdict(key, _Fate.KEPT, "scalar_progress_value", value, value)
    return _FieldVerdict(key, _Fate.DROPPED, "scalar_progress_value", value)


def _judge_field(key: str, value: Any) -> _FieldVerdict:
    if key not in _SAFE_PROGRESS_KEYS:
        return _UNSUPPORTED.judge(key, value)
    rule = _PROGRESS_FIELD_RULES.get(key)
    if rule is not None and isinstance(value, rule.accepts):
        return rule.judge(key, value)
    return _judge_plain(key, value)


def safe_progress_payload(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    verdicts = [_judge_field(key, value) for key, value in payload.items()]
    return _render_progress(event_type, verdicts, observe=redaction_observe_enabled())


def _render_progress(event_type: str, verdicts: list[_FieldVerdict], *, observe: bool) -> dict[str, Any]:
    """The payload the verdicts admit; in observe mode, plus each refusal's copy and ``would_redact``."""

    safe: dict[str, Any] = {"type": event_type}
    for verdict in verdicts:
        if verdict.fate in (_Fate.KEPT, _Fate.SCRUBBED):
            safe[verdict.key] = verdict.admitted
        elif observe and verdict.fate is _Fate.REFUSED:
            safe[verdict.key] = verdict.observed_copy()
    if observe:
        marks = {verdict.key: verdict.reason for verdict in verdicts if verdict.would_redact()}
        if marks:
            markers = safe.setdefault("would_redact", {})
            if isinstance(markers, dict):
                markers.update(marks)
    return safe


#: Observe-mode copy of a refused structure: containers walked, text line-redacted.
_OBSERVE_COPIES: tuple[tuple[type | tuple[type, ...], Callable[[Any], Any]], ...] = (
    (dict, lambda value: {str(key): _observe_value(item) for key, item in value.items()}),
    ((list, tuple), lambda value: [_observe_value(item) for item in value[:200]]),
    (str, lambda value: _observe_text(value, limit=1600)),
    ((int, float, bool, type(None)), lambda value: value),
)


def _observe_value(value: Any) -> Any:
    for types, copy in _OBSERVE_COPIES:
        if isinstance(value, types):
            return copy(value)
    return _observe_text(str(value), limit=500)
