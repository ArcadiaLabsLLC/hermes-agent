"""An ordinary chat's turn on a real session authority acts for the account the chat records, when whoever started it
may, and everything that looks the running turn up finds it."""

from __future__ import annotations

import json
import subprocess

import pytest

from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401 (the fixture)
from tests.agent_runtime.test_authority_turn_requester import _PEER, _owner, _signed_in

pytestmark = pytest.mark.timeout(180)  # a real gateway start

ACCOUNT, OTHER = "a" * 64, "b" * 64
_with_tools = pytest.mark.parametrize("persona_turns", ["toolsets: [lens, file, terminal, todo]\n"], indirect=True)


def _phone(account):
    return _signed_in(f'auth:v1:["eternia-device","","{account}"]')


def _stamped(authority, agent, account):
    async def before(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=agent,
                  client_scope=account)

    return before


_READS = {"tool": "tool_call", "args": {"calls": [{"name": "lens_read", "arguments": {"monitor": "status"}}]}}


@_with_tools
def test_a_turns_tools_act_for_its_chats_account_when_its_starter_may(persona_turns, monkeypatch):  # noqa: F811
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    agent = mint_instance(persona).id
    monkeypatch.setattr("agent_runtime.lens.tool.read_lens", lambda _args, store: {"acts_for": store.principal.scope})
    refused = {"error": "lens_turn_unbound"}
    for case, starter, account, answer in (
            ("this computer", _owner(), ACCOUNT, {"acts_for": ACCOUNT}),
            ("the account's own phone", _phone(ACCOUNT), ACCOUNT, {"acts_for": ACCOUNT}),
            ("another account's phone", _phone(OTHER), ACCOUNT, refused),
            ("an outsider", _PEER, ACCOUNT, refused),
            ("a phone, in a chat of no account", _phone(ACCOUNT), None, refused),
            ("signed out", _owner(), None, refused)):
        authority.identity, model.script = _owner(), [_READS, {"text": "read"}]
        session_id = authority.run(_made(authority, agent, account))
        authority.identity = starter
        authority.turn("how is my monitor?", session_id=session_id)
        assert json.loads(model.tool_results()[-1]) == answer, case


async def _made(authority, agent, account):
    rpc, _ = await authority.client()
    session_id = (await rpc("session.create", request_id=f"{agent}-{len(authority.held)}-{account}-{id(rpc)}",
                            cwd=str(authority.home), source="gui", follow_profile_config=True))["session_id"]
    await _stamped(authority, agent, account)(session_id)
    return session_id


@_with_tools
def test_what_looks_the_running_turn_up_finds_it(persona_turns, monkeypatch, tmp_path):  # noqa: F811
    """The plan, the calling agent (Work rows, Lens's proposal cap), the long-call bracket and the commit trailers."""
    from agent_runtime.chat_turn import live_turn_view
    from agent_runtime.lens.tool import _calling_persona
    from agent_runtime.vocabulary import current_turn_origin
    from agent_runtime.work.boards.calling_turn import calling_instance
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    agent, seen, repo = mint_instance(persona).id, {}, tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)

    def look(_args, store):
        view = live_turn_view(current_turn_origin()["turn_id"])
        seen.update(plan=view.plan, tools=[call.tool_name for call in view.tools], works=calling_instance().id,
                    proposes=_calling_persona())
        return {}

    monkeypatch.setattr("agent_runtime.lens.tool.read_lens", look)
    authority.identity = _owner()
    model.script = [
        {"tool": "todo", "args": {"todos": [{"id": "1", "content": "look", "status": "in_progress"}]}},
        _READS,
        {"tool": "terminal", "args": {"command": f"cd {repo} && git -c user.name=n -c user.email=e@x commit -q --allow-empty -m made"}},
        {"text": "done"}]
    turn = authority.turn("go", session_id=authority.run(_made(authority, agent, ACCOUNT)))
    assert turn.outcome == "completed", model.tool_results()
    assert [item["content"] for item in seen["plan"] or ()] == ["look"], seen
    assert (seen["works"], seen["proposes"]) == (agent, agent) and seen["tools"]
    log = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%B"], capture_output=True, text=True).stdout
    assert agent in log, (log, model.tool_results()[-1])
