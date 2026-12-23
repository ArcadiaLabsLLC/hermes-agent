"""An old chat saved under an agent's bare name, with no record of any copy, is that agent's: it moves to the agent's own
profile, runs on the session owner, and the person's first message puts it on an idle copy of the agent."""

import asyncio
import contextvars
import dataclasses
import json
import os
import types
import uuid
from pathlib import Path

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods
from agent_runtime.turn_requests import AuthorityClient
from gateway.owner_identity import host_owner_subject
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_adopt_chat import _old_chat, two_stores  # noqa: F401 - fixture
from tests.agent_runtime.test_authority_chat_verbs import MINE, OTHER, _call
from tests.agent_runtime.test_authority_client import _answered, _wait, start_owner  # noqa: F401 - fixture


def _rows(scope=MINE, **asked):
    from agent_runtime.agents import install_id

    reply = _call("runtime.operator.conversation.list", install_id=install_id(), client_scope=scope, limit=100, **asked)
    return {row["session_id"]: row for row in reply["result"]["conversations"]}


def _unreadable_archive(seat):
    from agent_runtime.agents import PersonaInstanceStore

    store = PersonaInstanceStore()
    store.write(dataclasses.replace(store.list_all()[0], id=seat))
    store.retire(seat, reason="test")
    store.retired_instance_archive_path(seat).write_text("{torn", encoding="utf-8")


def test_no_old_chat_is_left_out_in_silence(two_stores):  # noqa: F811
    """Every kind of holder with no live and no readable retired record: moved, another profile's, or named as waiting."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.old_chats import ChatNotAdopted, adopt_chat, adopt_legacy_chats
    from agent_runtime.old_chats.legacy_adoption import _settle_before_opening
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.profiles import create_profile, get_profile_dir
    from persistence.core.errors import AuthorityRefusal

    head, home, chats = two_stores
    ensure_install_identity(roots.store_root())
    create_profile("mika", no_alias=True, no_skills=True)
    AgentStore().save(AgentPersona(id="mika", display_name="Mika", role="agent", hermes_profile="mika"))
    AgentStore().save(AgentPersona(id="homeless", display_name="Homeless", role="agent", hermes_profile="gone"))
    _unreadable_archive("personainst_base_agent_7")
    mine, theirs = (_old_chat(head, f"personainst_{agent}", 5, persona=agent) for agent in ("base", "mika"))
    nobodys = [_old_chat(head, seat, 6) for seat in (
        "personainst_deleted",  # the bare name of an agent there is no more
        "personainst_homeless",  # of one whose profile is gone
        "personainst_base_agent_9",  # a copy whose record is gone, not retired
        "personainst_base_agent_7",  # a retired one whose archive does not read
        "personainst_profile_base",  # a profile's own channel, its record gone
        "base")]  # an id of before copies had one

    answer = adopt_legacy_chats(home)
    assert set(answer["adopted"]) == {*chats[:2], mine}
    # MUTATION: answer False for an agent nobody can name in ``_runs_here`` and they are neither moved nor told.
    assert answer["waiting"] == dict.fromkeys(nobodys, "agent_unreadable") and answer["left"] == len(nobodys)
    assert adopt_legacy_chats(home, only=[nobodys[0], theirs]) == {
        "adopted": [], "waiting": {nobodys[0]: "agent_unreadable"}}
    with pytest.raises(ChatNotAdopted, match="agent_unreadable"):
        adopt_chat(home, nobodys[0])
    with pytest.raises(AuthorityRefusal, match="agent_unreadable"):
        _settle_before_opening(types.SimpleNamespace(profile_id=home), nobodys[0])
    assert adopt_legacy_chats(get_profile_dir("mika"))["adopted"] == [theirs]
    assert {*nobodys, mine, theirs, *chats} <= _rows().keys()


@pytest.mark.timeout(90)  # a real gateway start in a process of its own
@pytest.mark.parametrize("copies", [1, 0])
def test_an_old_chat_on_a_bare_name_goes_on_with_an_idle_copy(start_owner, persona_turns, monkeypatch, copies):  # noqa: F811
    """Opened, written in, renamed and deleted on the owner; another account never sees it. With no copy, one is placed."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.old_chats import adopt_legacy_chats
    from agent_runtime.agents import AgentStore
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.workspaces import DEFAULT_WORKSPACE_ID, ensure_default_scope
    from hermes_cli.gateway_client import connect_gateway
    from hermes_constants import set_hermes_home_override
    from tests.agent_runtime.persona_instance_mint import mint_instance

    held, model, _persona = persona_turns
    home, head, store = held.home, Path(os.environ["HERMES_HOME"]), PersonaInstanceStore()
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    monkeypatch.setenv("HERMES_LAUNCHER_SPAWNED", "1")
    ensure_install_identity(roots.store_root())
    ensure_default_scope(boot=True)
    seats = [mint_instance("neko").id for _ in range(copies)]
    for seat in seats:
        store.patch_fields(seat, workspace_id=DEFAULT_WORKSPACE_ID)
    bare = "personainst_neko"
    chat = _old_chat(head, bare, 1)
    start_owner()
    assert adopt_legacy_chats(home) == {"adopted": [chat], "waiting": {}, "left": 0}
    moved = _rows()[chat]
    # As a removed copy's chat: Eternia opens it in the Default workspace.
    assert (moved["persona_id"], moved["persona_instance_id"], moved["holder_retired"], moved["workspace_id"],
            moved["openable"], moved["readable"], moved["display_name"]) == (
                "neko", bare, True, DEFAULT_WORKSPACE_ID, True, True, AgentStore().get("neko").display_name)

    async def rpc(verb, **params):
        set_hermes_home_override(home)
        async with connect_gateway() as viewer:
            return await viewer.rpc(verb, **params)

    def ask(verb, **params):
        return _answered(lambda: contextvars.copy_context().run(asyncio.run, rpc(verb, **params)))

    def mutate(operation, payload):
        now = ask("session.resume", session_id=chat)
        ask("session.mutate", session_id=chat, request_id=uuid.uuid4().hex, operation=operation, payload=payload,
            expected_revision=now["revision"], expected_generation=now["execution_generation"])

    assert "question 0" in json.dumps(ask("session.resume", session_id=chat)["messages"])
    assert _rows()[chat]["persona_instance_id"] == bare  # looking at it moves nothing
    pwd = {"tool": "terminal", "args": {"command": "pwd"}}
    model.script = [pwd, {"text": "the lighthouse"}, pwd, {"text": "still here"}]
    client = AuthorityClient()
    for number, said in enumerate(("the lighthouse", "still here")):
        sent = _answered(lambda: client.submit(home, chat, f"message {number}", subject=host_owner_subject(),
                                               submission_id=f"mine-{number}", turn_author=None))
        assert _wait(client, home, chat, sent["admission_id"], "terminal")["result"]["final_response"] == said
    assert "answer 0" in json.dumps(model.requests[0]["messages"])
    # MUTATION: make it current after the turn is composed and the first message runs in the home folder.
    first, second = (json.loads(result)["output"].strip() for result in (model.tool_results()[0], model.tool_results()[-1]))
    assert first == second != str(Path.home())
    [copy] = store.list_all()
    # MUTATION: leave ``_move_onto_a_copy`` out and the chat stays under the bare name, no copy's current one.
    assert (copy.default_chat_session_id, copy.workspace_id) == (chat, DEFAULT_WORKSPACE_ID)
    assert [copy.id] == seats if copies else copy.id != bare
    assert list(_rows(all_accounts=True)) == [chat]  # the placed copy left no empty chat of its own
    now = _rows()[chat]
    assert (now["persona_instance_id"], now["available"], now["holder_retired"], now["client_scope"]) == (
        copy.id, True, False, MINE)
    assert chat not in _rows(OTHER) and not _rows(OTHER, all_accounts=True).get(chat, {}).get("openable")
    assert ask("plugin.eternia-harness.chat_owner.readable", session_ids=[chat], client_scope=OTHER)["session_ids"] == []

    mutate("rename", {"title": "Lighthouse"})
    assert _rows()[chat]["title"] == "Lighthouse"
    mutate("delete", {})
    assert chat not in _rows(all_accounts=True) and store.get(copy.id).default_chat_session_id is None
