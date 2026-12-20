"""The operator tool-IO lane scrubs secret VALUES, never words or field names.

Reproduces the 2026-10-02 18:52Z QA turn (archive events.81417412 line 18100):
``open_app_tab`` refused with an ``auth_required`` envelope inside an ``error``
string, one line of JSON whose prose said "no access token". The console showed
``[redacted line — contained a secret]`` and nothing else; the verdict, the
message and the next step were all lost, and no secret was in the result.
"""

from __future__ import annotations

import json

import pytest

from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _tool_finished_payload, _tool_started_payload
from agent_runtime.agents import safe_progress_payload
from agent_runtime.vocabulary import REDACTED_SECRET_LINE, is_secret_field_name, scrub_secret_value_tree

_TOOL = "mcp__launcher_qa__mcp_launcher_qa_open_app_tab"
_INVOCATION = {"dismiss_onboarding": True, "reap_stale": False, "screenshot": False, "tab": "news"}

# Built, never spelled: fake credential VALUES in each shape the lane must catch.
_FAKE_JWT = "eyJ" + "a" * 20 + "." + "b" * 20 + "." + "c" * 20
_FAKE_SK = "sk-" + "Z9" * 12
_FAKE_BEARER = "Q" * 28


def _auth_required_envelope(**extra) -> dict:
    """The evidence turn's envelope, padded past the 1600-char head bound the way
    the real one was (its ``app`` section alone ran over a kilobyte)."""

    envelope = {
        "schema": "stagec_mcp_open_app_tab.safe.v1",
        "generated_at": "2026-10-02T18:52:40.020360Z",
        "app": {
            "transport": "direct_control",
            "launched_this_call": True,
            "profile": "stagec-smoke",
            "control_registry": {"state": "populated", "scopes": ["account.overlay", "shell.nav"] * 40},
        },
        "ok": False,
        "failure_class": "auth_required",
        "message_safe": (
            "Launcher is not authenticated (status=unauthenticated). Pass browser_login:true to run "
            "the staging login flow in-process, or call mcp_launcher_qa_dev_login first (QA builds; "
            "no access token) and retry."
        ),
        "warnings": [],
        "suggested_next_action": (
            "Call mcp_launcher_qa_dev_login; or retry with "
            '{"browser_login": true, "credential_profile": "stagec-smoke"}'
        ),
    }
    envelope.update(extra)
    return envelope


def _console_tool_result(raw_result: str) -> str:
    """What the operator console persists: producer payload, then the sink."""

    payload = _tool_finished_payload(
        "run.tool.finished", _TOOL, duration=220.77, is_error=True,
        result=raw_result, invocation=_INVOCATION,
    )
    return safe_progress_payload("run.tool.finished", payload)["tool_result"]


def test_an_auth_refusal_reaches_the_console_with_its_verdict_and_next_step():
    raw = json.dumps({"error": json.dumps(_auth_required_envelope())})
    assert len(raw) > 1600  # the evidence result was cut by the head bound too

    shown = _console_tool_result(raw)

    assert "[redacted line" not in shown
    head = shown.split("\n")
    assert head[0] == "ok: false"
    assert head[1] == 'failure_class: "auth_required"'
    assert head[2].startswith("message_safe: ") and "no access token" in head[2]
    assert head[3].startswith("suggested_next_action: ") and "credential_profile" in head[3]


def test_a_secret_value_in_the_same_result_is_still_scrubbed():
    """Positive control: same envelope, real-shaped secrets added. Every secret
    goes -- a line still carrying a secret assignment whole (operator_view) --
    and the verdict stays."""

    # Ahead of the long ``app`` section, so the head bound is not what hides them.
    envelope = {
        "access_token": _FAKE_JWT,
        "session": {"client_secret": "local-dev-shared-value", "user": "tony"},
        **_auth_required_envelope(
            message_safe=f"login failed: Authorization: Bearer {_FAKE_BEARER} rejected; key {_FAKE_SK}",
        ),
    }
    raw = json.dumps({"error": json.dumps(envelope)})

    shown = _console_tool_result(raw)

    for secret in (_FAKE_JWT, _FAKE_SK, _FAKE_BEARER, "local-dev-shared-value"):
        assert secret not in shown
    assert 'failure_class: "auth_required"' in shown
    lines = shown.split("\n")
    # access_token, the session holding client_secret, and the message naming an Authorization header.
    assert lines.count(REDACTED_SECRET_LINE) == 3
    assert "login failed" not in shown


def test_tool_input_keeps_field_names_and_drops_secret_values():
    # A passphrase with spaces: only the field rule removes all of it -- the prose
    # assignment rule stops at the first space.
    invocation = {"credential_profile": "stagec-smoke", "password": "correct horse battery staple", "tab": "news"}
    payload = _tool_started_payload("run.tool.started", _TOOL, invocation=invocation)

    shown = safe_progress_payload("run.tool.started", payload)["tool_input"]

    assert 'credential_profile: "stagec-smoke"' in shown
    assert "horse battery staple" not in shown
    assert shown.split("\n")[1] == REDACTED_SECRET_LINE


@pytest.mark.parametrize(
    ("key", "secret"),
    [
        ("access_token", True), ("accessToken", True), ("client_secret", True), ("x-api-key", True),
        ("password", True), ("Set-Cookie", True), ("credentials", True), ("pass\nword", True),
        ("credential_profile", False), ("token_count", False), ("max_tokens", False),
        ("secret_ref", False), ("failure_class", False),
    ],
)
def test_secret_field_names_are_read_by_their_tail(key, secret):
    assert is_secret_field_name(key) is secret


def test_a_boolean_under_a_secret_name_is_a_fact_not_a_secret():
    assert scrub_secret_value_tree({"token_present": True, "has_token": False, "token": None}) == {
        "token_present": True, "has_token": False, "token": None,
    }


# --------------------------------------------------------------------------- #
# the terminal output, command, target and path lanes (L2.21)                 #
# --------------------------------------------------------------------------- #


def test_terminal_command_and_output_keep_a_secret_word_and_drop_a_secret_value():
    """A word is not a secret on the command/output lanes either; a command carrying a credential
    assignment is hidden whole (operator_view)."""

    invocation = {"command": f"curl -H 'Authorization: Bearer {_FAKE_BEARER}' https://x/token/refresh"}
    result = {"exit_code": 1, "output": f"refresh failed: token expired\nkey={_FAKE_SK}\ndone"}

    started = safe_progress_payload(
        "run.tool.started", _tool_started_payload("run.tool.started", "terminal", invocation=invocation)
    )
    finished = safe_progress_payload(
        "run.tool.finished",
        _tool_finished_payload(
            "run.tool.finished", "terminal", duration=1.0, is_error=True, result=result, invocation=invocation
        ),
    )

    for payload in (started, finished):
        assert "command_full" not in payload
        assert _FAKE_BEARER not in json.dumps(payload)
    assert "refresh failed: token expired" in finished["output"]
    assert "done" in finished["output"]
    assert _FAKE_SK not in finished["output"]
    assert "[redacted line" not in finished["output"]


def test_target_and_changed_paths_keep_a_file_named_for_a_secret_word():
    started = safe_progress_payload(
        "run.tool.started",
        _tool_started_payload("run.tool.started", "read_file", invocation={"path": "agent_runtime/token_budget.py"}),
    )
    assert started["target_label"] == "agent_runtime/token_budget.py"

    from agent_runtime.vocabulary import operator_relative_paths

    paths = ["agent_runtime/token_budget.py", "docs/password-policy.md"]
    assert operator_relative_paths(paths) == paths


# --------------------------------------------------------------------------- #
# the value-redactor corpus: every display lane, one table (plan S0)          #
# docs/agent-runtime-harness/archive/redaction-one-value-redactor-2026-10-15.md
# --------------------------------------------------------------------------- #

import agent_runtime.store.event_summary as _event_summary
import agent_runtime.observability.health as _observability
from agent_runtime.vocabulary import clip_display_text
from agent_runtime.chat_turn.engine.profile_runner.dispatch_payloads import _agent_chat_target_label, _scrub_dispatch_order
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import _safe_command_label, _safe_reasoning_summary

# Built, never spelled. A GitHub-token shape carries no secret WORD, so a word
# list cannot see it; the assignment value is plain letters, so only the
# assignment rule can.
_FAKE_GH = "ghp_" + "A1" * 12
_FAKE_ASSIGNED = "hunter" + "Two" * 4


def _progress_lane(key: str):
    return lambda text: safe_progress_payload("run.progress", {key: text}).get(key)


#: Every lane that decides what an operator or a channel reader sees of a
#: free-text field. Short texts throughout: the excerpt lane bounds at 90.
_VALUE_LANES = {
    "progress.reasoning_summary": _progress_lane("reasoning_summary"),
    "progress.summary": _progress_lane("summary"),
    "progress.skill_name": _progress_lane("skill_name"),
    "progress.command_label": _progress_lane("command_label"),
    "progress.dispatch_target": _progress_lane("dispatch_target"),
    "progress.dispatch_order": _progress_lane("dispatch_order"),
    "dispatch_payloads.order": _scrub_dispatch_order,
    "dispatch_payloads.target_label": lambda text: _agent_chat_target_label(
        "agent_chat_send", {"target": "base", "message": text}
    ),
    "tool_payloads.command_label": lambda text: _safe_command_label({"command": text}),
    "tool_payloads.reasoning_summary": lambda text: _safe_reasoning_summary(("_thinking", text), {}),
    "events.text": lambda text: _event_summary._summary_field_text(text, limit=500),
    "observability.display_text": clip_display_text,  # health's summary clip
    "observability.reasoning_summary": lambda text: _observability._safe_event_payload(
        {"reasoning_summary": text}
    ).get("reasoning_summary"),
}

#: The operator tool-view lanes (``vocabulary.operator_view``): a line carrying a secret assignment goes whole.
_OPERATOR_VIEW_LANES = frozenset({"progress.dispatch_target", "progress.dispatch_order", "dispatch_payloads.order"})

#: The lanes that used to drop a field for looking like a PATH. They shorten an
#: absolute path to its name now; the operator lanes keep paths as they always did.
_PATH_LANES = (
    "progress.reasoning_summary", "progress.summary", "progress.command_label",
    "tool_payloads.command_label", "events.text",
    "observability.display_text", "observability.reasoning_summary",
)


@pytest.fixture
def _strict(monkeypatch):
    monkeypatch.setenv("HERMES_REDACTION_MODE", "strict")


@pytest.mark.parametrize("lane", sorted(_VALUE_LANES))
def test_corpus_a_a_secret_value_with_no_secret_word_is_blanked(lane, _strict):
    shown = _VALUE_LANES[lane](f"pushed with {_FAKE_GH} then retried")
    assert _FAKE_GH not in (shown or "")


@pytest.mark.parametrize("lane", sorted(_VALUE_LANES))
def test_corpus_b_a_secret_word_with_no_secret_value_survives(lane, _strict):
    text = "token_budget.py caps the password field"
    assert text in (_VALUE_LANES[lane](text) or "")


@pytest.mark.parametrize("lane", sorted(_VALUE_LANES))
def test_corpus_c_a_secret_value_beside_its_word_goes_and_the_rest_stays(lane, _strict):
    shown = _VALUE_LANES[lane](f"login used password={_FAKE_ASSIGNED} for the probe") or ""
    assert _FAKE_ASSIGNED not in shown
    if lane in _OPERATOR_VIEW_LANES:  # the operator view hides an assignment's line whole
        assert "for the probe" not in shown
    else:
        assert "login used password=" in shown and "for the probe" in shown


@pytest.mark.parametrize("lane", sorted(_VALUE_LANES))
def test_corpus_d_a_relative_path_survives(lane, _strict):
    assert "agent_runtime/token_budget.py" in (_VALUE_LANES[lane]("edited agent_runtime/token_budget.py") or "")


@pytest.mark.parametrize("lane", _PATH_LANES)
@pytest.mark.parametrize("path", ["/home/alice/proj/notes.txt", r"C:\Users\alice\proj\notes.txt", "~/proj/notes.txt"])
def test_corpus_e_an_absolute_path_is_shortened_to_its_name(lane, path, _strict):
    shown = _VALUE_LANES[lane](f"opened {path} to check") or ""
    assert "alice" not in shown and "proj" not in shown
    assert "opened" in shown and "notes.txt" in shown and "to check" in shown
