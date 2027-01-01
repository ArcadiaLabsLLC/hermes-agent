"""An ordinary chat's turn on a real session authority acts for the account the chat records, when whoever started it
may, and everything that looks the running turn up finds it."""

from __future__ import annotations

import json
import subprocess
import time

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_requester import _PEER, _mutate, _owner, _signed_in

pytestmark = pytest.mark.timeout(90)  # a real gateway start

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


def test_what_an_app_function_is_told_of_its_turn(persona_turns):  # noqa: F811
    """A widget lands under the reply that made it: by the install, the account, the chat and the message."""
    import asyncio

    from agent_runtime.agents import install_id
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.vocabulary import safe_assignment_token
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.agent_runtime.test_authority_turn_policy import _Eternia

    authority, model, persona = persona_turns
    agent, calls = mint_instance(persona).id, []
    ensure_install_identity(roots.store_root())
    page = {"name": "eternia_open_page", "method": "launcher.page.open", "description": "Open a page.",
            "parameters": {"type": "object", "properties": {}}, "reach": "pairedDevice", "always_loaded": True}

    async def declare(session_id):
        eternia = _Eternia({"launcher.app_functions.list": lambda _params: {"tools": [page]},
                            "launcher.page.open": lambda params: calls.append(params["_meta"]) or {}}, None)
        eternia.rpc, eternia.loop = (await authority.client(eternia))[0], asyncio.get_running_loop()
        await eternia.rpc("session.resume", session_id=session_id)
        eternia.token = (await eternia.rpc("plugin.eternia-harness.app_functions.declare", session_id=session_id,
                                           tools=[page]))["token"]

    for starter, origin, told in ((_owner(), "local", True), (_phone(ACCOUNT), "paired_device", True),
                                  (_PEER, "paired_device", False)):
        authority.identity = _owner()
        session_id = authority.run(_made(authority, agent, ACCOUNT))
        authority.identity = starter
        model.script = [{"tool": "eternia_open_page", "args": {}}, {"text": "opened"}]
        authority.turn(session_id=session_id, before=declare, submission_id="msg 1")
        assert calls.pop() == {"origin": origin, **({"invocation": {
            "channel": "operator", "install_id": install_id(), "client_scope": ACCOUNT, "session_id": session_id,
            "turn_id": safe_assignment_token("msg 1"), "turn_request_id": "msg 1", "persona_instance_id": agent,
            "profile": authority.home.name}} if told else {})}, model.tool_results()[-1]


@_with_tools
def test_a_chat_works_in_the_folder_chosen_for_it_else_in_its_own(persona_turns, tmp_path):  # noqa: F811
    """Never beside the owner process: an unnamed chat's files would land in the person's home folder."""
    import os
    import uuid
    from dataclasses import replace

    from agent_runtime.agents import AgentStore
    from agent_runtime.chat_turn import chat_folder
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.turn_requests import submit_lent_run
    from gateway.owner_identity import host_owner_subject
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, persona = persona_turns
    agent, project, moved, repo, lane = mint_instance(persona).id, *(tmp_path / n for n in ("project", "moved", "repo", "lane"))
    for folder in (project, moved, repo, lane):
        folder.mkdir()
    authority.identity = _owner()

    async def made(**named):
        rpc, _ = await authority.client()
        chat = (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui", follow_profile_config=True,
                          **named))["session_id"]
        await _stamped(authority, agent, None)(chat)
        return chat

    def works_in(chat, **turn):
        model.script = [{"tool": "terminal", "args": {"command": "pwd"}},
                        {"tool": "write_file", "args": {"path": "made.txt", "content": "x"}}, {"text": "done"}]
        assert authority.turn(session_id=chat, **turn).outcome == "completed", model.tool_results()
        folder = json.loads(model.tool_results()[-2])["output"].strip()
        assert os.path.exists(os.path.join(folder, "made.txt")), (folder, model.tool_results()[-1])
        return folder

    unnamed, named = authority.run(made()), authority.run(made(cwd=str(project)))
    own = str(chat_folder(unnamed))
    assert works_in(unnamed) == own
    model.script = [{"tool": "terminal", "args": {"command": "mkdir -p sub && cd sub && pwd"}}, {"text": "done"}]
    authority.turn(session_id=unnamed)
    assert works_in(unnamed) == os.path.join(own, "sub")  # where the agent left its shell
    assert works_in(named) == str(project)

    AgentStore().save(replace(persona, repo_scope=str(repo)))
    assert works_in(authority.run(made())) == str(repo)  # today's order: the agent's own repository first
    assert works_in(named) == str(project)
    authority.run(_mutate(authority, named, "workspace", cwd=str(moved)))
    assert works_in(named) == str(moved)

    client = AuthorityClient(authority.held["runner"], authority.loop)
    model.script = [{"tool": "terminal", "args": {"command": "pwd"}}, {"text": "done"}]
    sent = submit_lent_run(client, authority.home, named, "tidy", subject=host_owner_subject(), submission_id="work:r:1",
                           turn_author={"id": "work:r", "name": "Row", "is_bot": True}, workdir=str(lane))
    while client.receipt(authority.home, named, sent["admission_id"])["status"] != "terminal":
        time.sleep(0.1)
    assert json.loads(model.tool_results()[-1])["output"].strip() == str(lane)
    assert works_in(named) == str(moved)
