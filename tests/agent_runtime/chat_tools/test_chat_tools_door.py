"""The chat-tools door's consumer effects that no other test pins (close-out,
RT-PKG-WHAT-AN-AGENTS-TURN-MAY-USE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: what a persona's turn sees (``chat_tools.resolve_tool_visibility``,
``tests/agent_runtime/test_tool_visibility.py``); a toolset grant, its edition and platform refusals
(``tests/agent_runtime/test_persona_toolset_approve_rpc.py``); a preview naming the blocked tools without
writing (``tests/agent_runtime/test_profile_permission_subject.py``). These go through the wire door,
``serve_rpc.handle_request``, the way Eternia reaches them.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from agent_runtime import devices
from agent_runtime.chat_tools import bundled_toolsets
from agent_runtime.serve_methods import RpcContext, handle_request
from agent_runtime.vocabulary import CALLER_DEVICE, DEVICE_KIND_DEVICE, TIER_READ, RpcCaller


def _call(method: str, params: dict, caller: RpcCaller | None = None) -> dict:
    context = RpcContext() if caller is None else RpcContext(caller=caller)
    return handle_request({"jsonrpc": "2.0", "id": "d", "method": method, "params": params}, context)


def test_a_phone_paired_at_read_cannot_grant_a_persona_the_shell(tmp_path: Path, monkeypatch):
    """Killing mutation: declare ``runtime.persona.toolset.approve`` at ``TIER_READ`` -> the read-tier
    phone's grant runs and writes the approval, red."""
    from agent_runtime.agents import AgentStore

    monkeypatch.setattr(AgentStore, "get", lambda self, pid: SimpleNamespace(id=pid, hermes_profile=None))
    monkeypatch.setattr(bundled_toolsets, "persona_home", lambda _persona: tmp_path)
    monkeypatch.setattr(bundled_toolsets, "profile_name", lambda: bundled_toolsets.DESKTOP_PROFILE)
    monkeypatch.setattr("hermes_cli.steward.is_bundled_payload", lambda _root: True)
    monkeypatch.setattr(devices, "gateway_access_allowed", lambda: True)
    phone = RpcCaller(kind=CALLER_DEVICE, transport="gateway", connection_key="c1", device_id="phone",
                      device_tier=TIER_READ, device_kind=DEVICE_KIND_DEVICE)
    params = {"persona_id": "neko", "toolset": "terminal", "mode": "grant", "reason": "door"}
    reply = _call("runtime.persona.toolset.approve", params, phone)
    assert reply["error"]["data"]["reason"] == "scope_denied", reply
    assert not (tmp_path / "approvals").exists()


def test_a_preview_for_a_profile_that_is_not_there_is_refused_by_name(monkeypatch):
    """Killing mutation: drop ``_permission``'s ``if refusal is not None: return refusal`` -> the preview
    runs for the missing profile and answers without its refusal, red."""
    reply = _call("runtime.persona.permission.preview",
                  {"persona_id": "profile:no-such-profile", "session_id": "s1", "mode": "read_only"})
    assert reply["error"]["data"] == {"ok": False, "error": "profile not found: no-such-profile"}, reply


def test_an_unmatched_never_defer_name_is_warned_once_per_process(monkeypatch, caplog):
    """Killing mutation: drop ``warn_unmatched_never_defer``'s ``if item not in UNMATCHED_WARNED`` -> the
    second recomputation logs the same warning again, red."""
    from tools.deferral import ToolSearchConfig
    from tools.registry import ToolRegistry

    from agent_runtime.chat_tools import never_defer

    monkeypatch.setattr(never_defer, "UNMATCHED_WARNED", set())
    config = ToolSearchConfig.from_raw({"never_defer": ["no_such_tool"]})
    with caplog.at_level("WARNING"):
        for _ in range(2):
            found = never_defer.warn_unmatched_never_defer(ToolRegistry(), config)
    assert [item.name for item in found] == ["no_such_tool"]
    assert [r.getMessage() for r in caplog.records].count(found[0].message()) == 1, caplog.text

