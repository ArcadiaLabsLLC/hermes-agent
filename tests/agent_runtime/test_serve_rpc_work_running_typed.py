"""What is running now has typed calls on the running Hermes: ``runtime.work.running.list`` / ``.peek``.

Row ``RT-EVERY-ACTION-ETERNIA-SENDS-HAS-A-TYPED-CALL-ON-THE-RUNNING-HERMES``, family "work": the twins of
``harness work list`` / ``harness work peek``, over ONE builder (``running_work_listing``) and
``peek_work``. Also pins ``persona.elevate_tools_once``'s typed call: it is ``runtime.persona.permission.set``
with ``mode: unbounded`` and one turn — the argv verb Eternia rendered, no wider. Killing mutations per test.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.serve_methods import serve_rpc
from agent_runtime.running_work import surface
from tests.agent_runtime.test_serve_rpc_agent_create import qa_persona  # noqa: F401  (fixture)


def _rpc(method, **params):
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "w", "method": method, "params": params})


ROWS = [
    {"work_id": "terminal:a", "kind": "terminal", "label": "b-build"},
    {"work_id": "terminal:b", "kind": "terminal", "label": "a-serve"},
    {"work_id": "chat_turn:c", "kind": "chat_turn", "label": "c-turn"},
]


@pytest.fixture
def projection(monkeypatch):
    def build(accountant, sees=None):
        return {"rows": [dict(row) for row in ROWS], "sources": {"terminal": "ok"}, "counts": {"rows": 3},
                "ambient": {"home": "here"}}

    monkeypatch.setattr(surface, "build_running_work", build)


def test_the_list_is_the_argv_envelope(projection, monkeypatch):
    """Mutation: have the argv verb build its own envelope without ``sources`` -> the two differ, red."""
    from hermes_cli.harness_parts import work_commands

    reply = _rpc("runtime.work.running.list")["result"]
    assert reply["kind"] == "list" and reply["item_kind"] == "running_work"
    assert [row["work_id"] for row in reply["items"]] == ["terminal:a", "terminal:b", "chat_turn:c"]
    assert reply["sources"] == {"terminal": "ok"} and reply["counts"] == {"total": 3, "unavailable_sources": 0}
    assert reply["ambient"] == {"home": "here"} and "completeness" in reply

    printed = []
    monkeypatch.setattr(work_commands, "emit_envelope", lambda envelope, **_: printed.append(envelope))
    assert work_commands._cmd_work_list(SimpleNamespace(kind=None, limit=None, sort=None, json=True)) == 0
    assert printed == [reply]


def test_the_list_filters_sorts_and_cuts_at_its_limit(projection):
    """Mutation: drop ``limit=limit`` in the method -> three rows and ``truncated`` false, red."""
    reply = _rpc("runtime.work.running.list", kind="terminal", sort="label", limit=1)["result"]
    assert [row["work_id"] for row in reply["items"]] == ["terminal:b"]
    assert reply["truncated"] is True


def test_a_kind_filtered_list_counts_only_its_kind(projection):
    """The counts are the listed kind's rows, counted before the limit cut. KILLING MUTATION:
    ``running_work_listing`` counting ``projection["rows"]`` -> total 3, red."""
    reply = _rpc("runtime.work.running.list", kind="terminal", limit=1)["result"]
    assert reply["counts"]["total"] == 2
    assert _rpc("runtime.work.running.list", kind="chat_turn")["result"]["counts"]["total"] == 1


@pytest.mark.parametrize("params", [{"kind": "nonsense"}, {"limit": 0}, {"limit": True}, {"limit": "2"},
                                    {"kind": 3}, {"other": 1}])
def test_a_malformed_list_is_refused(projection, params):
    reply = _rpc("runtime.work.running.list", **params)
    assert reply["error"]["code"] == serve_rpc.ERR_INVALID_PARAMS
    assert reply["error"]["data"]["reason"] == "invalid_request"


def test_an_unknown_kind_names_the_supported_ones(projection):
    data = _rpc("runtime.work.running.list", kind="nonsense")["error"]["data"]
    assert "terminal" in data["supported"]


def test_both_lists_are_on_the_manifest():
    from agent_runtime.serve_methods import manifest

    names = set(manifest()["methods"])
    assert {"runtime.work.running.list", "runtime.work.list"} <= names


def test_elevate_tools_once_is_the_typed_permission_set(qa_persona):
    """``persona.elevate_tools_once``'s argv (``harness persona permission set --mode unbounded --turns 1
    --ttl-seconds N``) has its typed call already: the same handler, so the same approval posture.
    Mutation: drop ``unbounded`` from ``SUPPORTED_PERMISSION_MODES`` -> the call is refused, red."""
    reply = _rpc("runtime.persona.permission.set", persona_id="qa", session_id="sess-elevate", mode="unbounded",
                 reason="one bounded unlock", turns=1, ttl_seconds=240)
    assert "result" in reply, reply
    permission = reply["result"]["permission"]
    assert permission["mode"] == "unbounded" and permission["turns_remaining"] == 1
    assert permission["expires_at"] and permission["session_id"] == "sess-elevate"
