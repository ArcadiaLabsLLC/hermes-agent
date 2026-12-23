"""A helper that runs on after its agent's turn is steered, stopped and read as the list shows it, and by nobody
else."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.session_owner import _signed_in
from tests.agent_runtime.test_authority_chat_verbs import OTHER

pytestmark = pytest.mark.timeout(60)  # a real gateway start and its turns


class _HeldHelper(list):
    """The agent hands its first message to a helper, whose answer waits for ``ends``."""

    def __init__(self, model, ends):
        super().__init__([1])
        self.model, self.ends, self.handed = model, ends, False

    def pop(self, _index=0):
        last = json.dumps(self.model.requests[-1]["messages"][-1])
        if '"role": "user"' in last and "look around" in last:
            return {"text": "looked", "until": self.ends}
        if self.handed:
            return {"text": "I will wait"}
        self.handed = True
        return {"tool": "delegate_task", "args": {"goal": "look around", "context": "x"}}


@pytest.fixture
def outlived(persona_turns):  # noqa: F811
    """A chat whose turn is over and whose helper still runs, its agent gone from memory as after a model switch."""
    authority, model, _persona = persona_turns
    runner, ends = authority.held["runner"], threading.Event()
    model.script = _HeldHelper(model, ends)
    chat = authority.turn("go").session_id

    def ask(verb, session_id=chat, refused=False, acting=None, **params):
        async def asked():
            rpc, _ = await authority.client()
            if acting:
                await rpc("plugin.eternia-harness.chat_owner.acting", client_scope=acting)
            return await rpc(verb, refused=refused, session_id=session_id, **params)
        return authority.run(asked())

    def helpers():
        return ask("subagent.list")["subagents"]

    (row,) = wait_for(helpers, 20, what="the running helper")
    runner._evict_cached_agent(authority.held["authority"].sessions[chat].route)
    yield SimpleNamespace(authority=authority, chat=chat, ask=ask, helpers=helpers, helper=row["subagent_id"], row=row)
    ends.set()


def test_it_is_steered_and_stopped_and_ends(outlived):
    # MUTATION: answer upstream's own word in ``reach_every_listed_helper`` and it reads rejected, then not found.
    helper = {"subagent_id": outlived.helper}
    assert outlived.ask("subagent.steer", text="look left", **helper)["status"] == "queued"
    assert outlived.ask("subagent.interrupt", **helper)["found"] is True
    wait_for(lambda: not outlived.helpers(), 20, what="its end")
    # Over: neither says it was reached.
    assert outlived.ask("subagent.steer", text="look left", **helper)["status"] == "rejected"
    assert outlived.ask("subagent.interrupt", **helper)["found"] is False


def test_another_chats_helper_is_neither_steered_nor_stopped(outlived):
    # MUTATION: take every running helper for this chat's in ``_record_on_the_chats_list`` and the other chat stops it.
    helper = {"subagent_id": outlived.helper}
    other = outlived.authority.turn("hello").session_id
    assert outlived.ask("subagent.steer", other, text="x", **helper)["status"] == "rejected"
    assert outlived.ask("subagent.interrupt", other, **helper)["found"] is False
    # Another account, and another profile, reach nothing of it.
    for who in ({"acting": OTHER}, {"profile": "default"}):
        outlived.ask("subagent.steer", refused=True, text="x", **helper, **who)
        outlived.ask("subagent.interrupt", refused=True, **helper, **who)
    outlived.authority.identity = {"user_id": "test", "capabilities": ["session:read"]}  # may read the chat, no more
    outlived.ask("subagent.steer", refused=True, text="x", **helper)
    outlived.ask("subagent.interrupt", refused=True, **helper)
    assert [row["subagent_id"] for row in outlived.helpers()] == [outlived.helper]


def test_its_output_still_shows_and_only_to_who_may_read_the_chat(outlived):
    """Mutations, each red: answer upstream's own word in ``showing`` (no output); skip upstream's own (another account
    reads it); take every running helper for this chat's in ``_record_on_the_chats_list`` (another chat reads it)."""
    def tail():
        said = outlived.ask("subagent.tail", subagent_id=outlived.helper)
        return said if said["available"] else None

    assert "look around" in wait_for(tail, 20, what="its output")["text"]
    helper = {"subagent_id": outlived.helper}
    other = outlived.authority.turn("hello").session_id
    said = outlived.ask("subagent.tail", other, **helper)
    assert (said["available"], said["text"]) == (False, "")
    for who in ({"acting": OTHER}, {"profile": "default"}):
        outlived.ask("subagent.tail", refused=True, **helper, **who)
    outlived.authority.identity = {"user_id": "test", "capabilities": []}  # may not read the chat
    outlived.ask("subagent.tail", refused=True, **helper)


def test_an_agent_on_the_installs_model_stays_after_its_turn(persona_turns):  # noqa: F811
    authority, model, _persona = persona_turns
    signed_in, own = _signed_in(model), authority.home / "config.yaml"
    (Path(os.environ["HERMES_HOME"]) / "config.yaml").write_text(signed_in, encoding="utf-8")
    own.write_text(own.read_text(encoding="utf-8").replace(signed_in, ""), encoding="utf-8")
    chat = authority.turn("one").session_id
    assert authority.held["authority"].sessions[chat].route in authority.held["runner"]._agent_cache


@pytest.mark.parametrize("still,answered,says", [(True, True, "it still runs"), (False, True, None),
                                                 (False, False, "the chat owner did not say whether it still runs")])
def test_a_stop_that_did_not_get_through_is_no_end(monkeypatch, still, answered, says):
    from agent_runtime import store
    from agent_runtime.running_work.running import cancel

    chat = SimpleNamespace(home="h", session_id="c")
    works = [SimpleNamespace(background=(("d1", chat),), answered=True),
             SimpleNamespace(background=(("d1", chat),) if still else (), answered=answered)]
    monkeypatch.setattr(store, "owner_work", lambda: works.pop(0))
    monkeypatch.setattr(cancel, "owner_client", lambda: SimpleNamespace(stop_helper=lambda *_: False))
    answer = cancel._stopped_by_the_owner("delegation:d1", "delegation", "d1")
    assert answer.get("outcome") == (None if says else "already_finished") and answer.get("detail") == says
