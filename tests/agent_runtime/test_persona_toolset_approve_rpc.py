"""``runtime.persona.toolset.approve`` and ``.list``: a person's switch on each toolset an agent has, on both editions,
and the bundled edition's own opt-ins."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_runtime.chat_tools import bundled_toolsets as bt
from agent_runtime.rpc_methods import console_operations as rpc
from agent_runtime.serve_methods import ERR_CONFLICT, ERR_INVALID_PARAMS
from agent_runtime.serve_methods import method_tier


def _persona(persona_id="neko"):
    from agent_runtime.vocabulary import AgentPersona

    return AgentPersona(id=persona_id, display_name="Neko", role="agent")


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    from agent_runtime.agents import AgentStore

    monkeypatch.setattr(AgentStore, "get", lambda self, pid: _persona(pid))
    monkeypatch.setattr(bt, "persona_home", lambda _persona: tmp_path)
    monkeypatch.setattr(bt, "profile_name", lambda: bt.DESKTOP_PROFILE)
    return tmp_path


def _edition(monkeypatch, bundled: bool) -> None:
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: bundled)


def _call(mode: str, toolset: str = "terminal") -> dict:
    return rpc.toolset_approve("r", {"persona_id": "neko", "toolset": toolset, "mode": mode, "reason": "site"})


def test_grant_then_revoke_reports_the_persona_s_approvals(home, monkeypatch):
    _edition(monkeypatch, True)
    granted = _call("grant")
    assert granted["result"]["toolset_approvals"] == ["terminal"], granted
    assert "terminal" not in bt.bundled_disabled_toolsets(_persona())
    assert _call("revoke")["result"]["toolset_approvals"] == []
    assert method_tier("runtime.persona.toolset.approve") == "console"


@pytest.mark.parametrize("bundled", [False, True])
def test_a_group_is_switched_whole_and_told_once(home, monkeypatch, bundled):
    """Killing mutation: write each toolset as it is judged and the refused group leaves ``web`` off."""
    from agent_runtime import store

    _edition(monkeypatch, bundled)
    told = []
    monkeypatch.setattr(store, "emit_store_event", lambda _log, kind, body, **_kw: told.append((kind, body["persona_id"])))

    def switch(mode, *toolsets):
        return rpc.toolset_approve("r", {"persona_id": "neko", "toolsets": list(toolsets), "mode": mode})

    def off():
        return {row["toolset"]: row["off_by"] for row in _list()["result"]["toolsets"] if not row["on"]}

    before = off()
    for toolset, reason in (("clarify", "toolset_always_on"), ("no-such-toolset", "toolset_not_the_agents")):
        refused = switch("revoke", "web", toolset)["error"]["data"]
        assert (refused["reason"], refused["toolset"], off(), told) == (reason, toolset, before, [])
    answer = switch("revoke", "web", "file")["result"]
    assert [(row["toolset"], row["on"], row["off_by"]) for row in answer["toolsets"]] == [
        ("web", False, "person"), ("file", False, "person")]
    assert off() == {**before, "web": "person", "file": "person"} and told == [("persona.updated", "neko")]
    assert switch("revoke", "file", "web")["result"]["toolsets"] == answer["toolsets"][::-1]  # as they stand already
    assert len(told) == 1
    assert switch("grant", "web", "file")["result"]["toolsets"][0]["off_by"] is None and off() == before
    assert len(told) == 2
    for wrong in ({"toolsets": []}, {"toolsets": [1]}, {"toolsets": ["web"], "toolset": "file"}, {}):
        reply = rpc.toolset_approve("r", {"persona_id": "neko", "mode": "grant", **wrong})
        assert reply["error"]["code"] == ERR_INVALID_PARAMS


def test_a_refused_toolset_and_a_bad_mode_are_typed(home, monkeypatch):
    _edition(monkeypatch, True)
    assert _call("grant", "discord")["error"]["data"]["reason"] == "toolset_no_platform"
    assert _call("allow")["error"]["code"] == ERR_INVALID_PARAMS


# ``runtime.persona.toolset.list`` — the approve verb's read (RT-PERSONA-TOOLSET-APPROVALS-READ).


def _list(persona_id: str = "neko") -> dict:
    return rpc.toolset_list("r", {"persona_id": persona_id})


def _offer(reply: dict, toolset: str = "terminal") -> dict:
    return next(row for row in reply["result"]["toolsets"] if row["toolset"] == toolset)


def test_list_reports_a_granted_toolset(home, monkeypatch):
    _edition(monkeypatch, True)
    _call("grant")
    reply = _list()
    assert reply["result"]["edition_not_bundled"] is False and reply["result"]["persona_id"] == "neko"
    assert _offer(reply) == {"toolset": "terminal", "on": True, "granted": True, "off_by": None, "locked": None,
                             "tools": ["process_manage", "terminal"]}
    assert method_tier("runtime.persona.toolset.list") == "console"


def test_list_reports_an_offered_toolset_not_granted(home, monkeypatch):
    _edition(monkeypatch, True)
    reply = _list()
    assert (_offer(reply)["on"], _offer(reply)["off_by"]) == (False, "install")
    assert _offer(reply, "clarify")["locked"] == "toolset_always_on" and _offer(reply, "file")["on"]
    assert "discord" not in {row["toolset"] for row in reply["result"]["toolsets"]}  # no platform: not offered


def test_list_for_an_unknown_persona_is_refused(home, monkeypatch):
    from agent_runtime.agents import AgentStore

    def missing(self, pid):
        raise KeyError(pid)

    _edition(monkeypatch, True)
    monkeypatch.setattr(AgentStore, "get", missing)
    reply = _list("ghost")
    assert reply["error"]["code"] == ERR_CONFLICT
    assert reply["error"]["data"]["reason"] == "persona_not_found"
    assert _list("")["error"]["code"] == ERR_INVALID_PARAMS
