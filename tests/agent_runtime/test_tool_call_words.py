"""What a tool call shows an operator beyond upstream's own events: its words while it runs, a finished call's extra
fields, the plan it left. A secret VALUE never shows; a secret WORD, a field name and the verdict always do."""

from __future__ import annotations

import json

import pytest

from agent_runtime.chat_turn import safe_operator_output, safe_operator_result, tool_extra
from agent_runtime.chat_turn.engine.profile_runner.tool_payloads import safe_label, started_call
from agent_runtime.chat_turn.record.plan_fields import _TODO_STATE_MAX_CONTENT, _TODO_STATE_MAX_ITEMS, todo_state_items
from agent_runtime.vocabulary import REDACTED_SECRET_LINE, is_secret_field_name, scrub_secret_value_tree
from tools.todo_tool import TodoStore, todo_tool

# Built, never spelled: a fake credential VALUE in each shape. A GitHub-token shape carries no secret WORD, so a word
# list cannot see it; the assigned value is plain letters, so only the assignment rule can.
_JWT = "eyJ" + "a" * 20 + "." + "b" * 20 + "." + "c" * 20
_SK = "sk-" + "Z9" * 12
_BEARER = "Q" * 28
_GH = "ghp_" + "A1" * 12
_ASSIGNED = "hunter" + "Two" * 4


# --- a call that runs ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("tool, args, preview", [
    ("terminal", {"command": "rg --files /home/x/foo"}, "rg --files /home/x/foo"),
    ("read_file", {"path": "lib/library/petdex_menu.dart"}, "Started tool read_file: lib/library/petdex_menu.dart"),
    ("read_file", {"path": "/home/x/proj/lib/a.dart"}, "Started tool read_file: …/proj/lib/a.dart"),
    ("read_file", {"path": "docs/password-policy.md"}, "Started tool read_file: docs/password-policy.md"),
    ("search_files", {"pattern": "PetdexTile", "path": "lib"}, "Started tool search_files: PetdexTile in lib"),
    ("agent_chat_send", {"target": "dev", "message": "review\n the results"},
     "Started tool agent_chat_send: → dev: review the results"),
])
def test_a_running_call_says_what_it_acts_on(tool, args, preview):
    assert started_call(tool, args)["preview"] == preview


#: What reaches the live view for a text: a command, a target, a message to a teammate and the teammate's own name.
_RUNNING = {
    "command": lambda text: started_call("terminal", {"command": text}),
    "target": lambda text: started_call("search_files", {"pattern": text}),
    "message": lambda text: started_call("agent_chat_send", {"target": "dev", "message": text}),
    "teammate": lambda text: started_call("agent_chat_send", {"target": text, "message": "hi"}),
}


@pytest.mark.parametrize("lane", sorted(_RUNNING))
@pytest.mark.parametrize("text, secret", [
    (f"pushed with {_GH} then retried", _GH), (f"login used password={_ASSIGNED} for the probe", _ASSIGNED),
    (f"curl -H 'Authorization: Bearer {_BEARER}' https://x/token/refresh", _BEARER)])
def test_a_running_call_shows_no_secret_value(lane, text, secret):
    assert secret not in json.dumps(_RUNNING[lane](text))


def test_only_a_foreground_command_has_a_deadline():
    def deadline(**args):
        return started_call("terminal", {"command": "pytest", **args})["timeout_seconds"]

    assert deadline(timeout=30) == 30 and deadline() > 0
    assert deadline(background=True) is None and deadline(timeout=10**9) is None


def test_a_tool_or_call_named_like_a_secret_is_not_named():
    assert safe_label("call_abc-123") == "call_abc-123"
    assert safe_label(_GH) is None and safe_label("../etc/passwd") is None


# --- a call's output and result ------------------------------------------------------------------------------------


def test_a_terminals_output_hides_the_secret_and_keeps_the_rest():
    shown = safe_operator_output("terminal", {"exit_code": 1, "output": (
        f"refresh failed: token expired\nkey={_SK}\napi_key={_ASSIGNED}\n/home/x/foo/bar.dart")})

    assert _SK not in shown and _ASSIGNED not in shown
    assert shown.startswith("refresh failed: token expired\n") and shown.endswith("\n/home/x/foo/bar.dart")
    assert safe_operator_output("read_file", {"output": "text"}) is None


def _refusal(**extra) -> dict:
    """An auth refusal as a tool gives it, its verdict past the bound: the ``app`` section alone runs over a kilobyte."""

    return {**extra, "app": {"scopes": ["account.overlay", "shell.nav"] * 60}, "ok": False,
            "failure_class": "auth_required",
            "message_safe": extra.get("message_safe", "Not signed in (no access token). Sign in and retry."),
            "suggested_next_action": 'retry with {"credential_profile": "smoke"}'}


def test_a_refusal_leads_with_its_verdict_and_next_step():
    """Seen 2026-10-02: one line of JSON whose prose said "no access token" was hidden whole, the verdict with it."""
    shown = safe_operator_result({"error": _refusal()}).split("\n")

    assert shown[:2] == ["ok: false", 'failure_class: "auth_required"']
    assert "no access token" in shown[2] and "credential_profile" in shown[3]
    assert shown[-1] == "…(rest truncated)…"


def test_a_secret_in_a_refusal_goes_and_the_verdict_stays():
    shown = safe_operator_result({"error": _refusal(
        access_token=_JWT, session={"client_secret": "local-dev-shared-value", "user": "tony"},
        message_safe=f"login failed: Authorization: Bearer {_BEARER} rejected; key {_SK}")})

    assert [secret for secret in (_JWT, _SK, _BEARER, "local-dev-shared-value") if secret in shown] == []
    assert 'failure_class: "auth_required"' in shown and shown.count(REDACTED_SECRET_LINE) == 3


@pytest.mark.parametrize("key", ["password", "pass\nword", "credentials", "Set-Cookie"])
def test_a_secret_field_loses_its_whole_value_and_its_neighbours_stay(key):
    """A value with spaces goes to its end, also under a name no line rule knows and past a line break in the key."""
    shown = safe_operator_result({"credential_profile": "smoke", key: "correct horse battery staple", "tab": "news"})

    assert "correct" not in shown and "staple" not in shown
    assert shown.startswith('credential_profile: "smoke"\n') and shown.endswith('\ntab: "news"')


@pytest.mark.parametrize("key, secret", [
    ("access_token", True), ("accessToken", True), ("client_secret", True), ("x-api-key", True), ("password", True),
    ("Set-Cookie", True), ("credentials", True), ("pass\nword", True), ("credential_profile", False),
    ("token_count", False), ("max_tokens", False), ("secret_ref", False), ("failure_class", False)])
def test_secret_field_names_are_read_by_their_tail(key, secret):
    assert is_secret_field_name(key) is secret


def test_a_boolean_under_a_secret_name_is_a_fact_not_a_secret():
    facts = {"token_present": True, "has_token": False, "token": None}
    assert scrub_secret_value_tree(facts) == facts


class _Unrenderable:
    def __repr__(self):
        raise RecursionError("too deep")

    __str__ = __repr__


def test_a_result_nothing_can_render_is_left_out():
    assert safe_operator_result([_Unrenderable()]) is None
    assert safe_operator_result(["renderable"]) == '["renderable"]'


# --- a finished call's extra fields --------------------------------------------------------------------------------


@pytest.mark.parametrize("args", [
    {"patch": "*** Begin Patch\n*** Update File: lib/a.dart\n@@\n-old\n+new\n*** Add File: test/a_test.dart\n+x\n*** End Patch\n"},
    {"diff": "diff --git a/lib/a.dart b/lib/a.dart\n--- a/lib/a.dart\n+++ b/lib/a.dart\n@@ -1 +1 @@\n-x\n+y\n"
             "diff --git a/test/a_test.dart b/test/a_test.dart\n"}])
def test_a_patch_whose_result_lists_no_file_names_them_from_its_headers(args):
    assert tool_extra("patch", args, {"success": True})["changed_paths"] == ["lib/a.dart", "test/a_test.dart"]


@pytest.mark.parametrize("tool, args, mode", [
    ("apply_patch", {}, "patch"), ("patch", {"mode": "../../etc/passwd"}, "replace"), ("patch", {"mode": "patch"}, "patch")])
def test_a_patch_says_its_grammar_and_never_the_callers_own_word(tool, args, mode):
    assert tool_extra(tool, args, {"success": True})["patch_mode"] == mode


def test_a_message_to_a_teammate_names_it():
    assert tool_extra("agent_chat_send", {"target": "q" * 200, "message": "hi"}, None) == {"dispatch_target": "q" * 120}
    assert tool_extra("agent_chat_send", {"target": _GH, "message": "hi"}, None) == {}
    assert tool_extra("agent_chat_threads", {"target": "dev"}, None) == {}


# --- the plan a call left -----------------------------------------------------------------------------------------


def _step(name, status="pending", **more):
    return {"id": name, "content": name, "status": status, **more}


def test_a_plan_counts_what_the_store_holds_and_a_refused_write_counts_nothing():
    """``TodoStore.write`` keeps its earlier list when it refuses, so what was asked is not the plan."""
    store = TodoStore()
    asked = {"todos": [_step("build", "completed"), _step("ship", "in_progress"), _step("tell")]}
    assert tool_extra("todo_list", asked, todo_tool(asked["todos"], store=store)) == {
        "plan_progress": {"done": 1, "total": 3, "current": "ship", "current_index": 2}}

    refused = {"todos": [{"id": "b", "content": "", "status": "pending"}]}
    assert tool_extra("todo_list", refused, todo_tool(refused["todos"], store=store)) == {}
    assert tool_extra("todo", asked, "not-json{")["plan_progress"]["total"] == 3
    assert tool_extra("read_file", asked, json.dumps(asked)) == {}


def test_a_step_keeps_its_parent_only_when_the_reader_gets_that_parent():
    """RT-TODO-STATE-KEEPS-STEP-PARENT."""
    steps = [_step(f"s{at}") for at in range(_TODO_STATE_MAX_ITEMS)] + [_step("late")]
    steps[1]["parent"], steps[2]["parent"], steps[3]["parent"] = "s0", "late", "s3"

    shown = todo_state_items(steps)
    assert len(shown) == _TODO_STATE_MAX_ITEMS
    assert {step["id"]: step["parent"] for step in shown if "parent" in step} == {"s1": "s0"}


def test_a_step_shows_no_secret_value():
    """MUTATION: leave the scrub out of ``todo_state_items`` -> the key shows, live and on the running row, red."""
    [step, long, odd] = todo_state_items([_step("a", "in_progress") | {"content": f"use {_SK} now"},
                                          {"id": "b", "content": "x" * (_TODO_STATE_MAX_CONTENT - 12) + f" {_GH}"},
                                          {"id": "", "content": None, "status": "weird"}])

    assert _SK not in step["content"] and step["content"].endswith(" now")
    assert "ghp_" not in long["content"] or _GH[:10] not in long["content"]
    assert odd == {"id": "?", "content": "(no description)", "status": "pending"}
