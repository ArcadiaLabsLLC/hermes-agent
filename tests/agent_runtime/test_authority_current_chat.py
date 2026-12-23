"""On the session owner an agent's current chat, where its schedules, Work and messaging go on, is the one the person
last wrote in. Real turns, as ``test_authority_turn_policy``.
"""

from __future__ import annotations

import functools
import hashlib
import json
import uuid

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_requester import _automatic_turn, _owner, _PEER, _PHONE, _signed_in

pytestmark = pytest.mark.timeout(180)  # a real gateway start

_AGENT = _signed_in('auth:v1:["eternia-agent","","neko"]')


@pytest.fixture
def seat(persona_turns):  # noqa: F811
    """``(authority, model, agent id, say, current)``: ``say`` runs one turn as ``identity``, in a new chat of the agent
    unless one is named, and answers its chat; ``current`` is the agent's current chat."""
    from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, _persona = persona_turns
    agent = mint_instance("neko").id

    async def stamp(session_id, lent=None):
        rpc, _ = await authority.client()
        if lent:
            await rpc("plugin.eternia-harness.submission.lend", session_id=session_id, submission_id=lent,
                      model_text="Answer in one line.")
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=agent,
                  client_scope="a" * 64)

    def say(chat=None, identity=None, **submit):
        authority.identity = identity or _owner()
        lent = str(submit.get("submission_id") or "").startswith("lent:") and submit["submission_id"]
        turn = authority.turn(session_id=chat, before=None if chat else functools.partial(stamp, lent=lent), **submit)
        assert turn.outcome == "completed", turn.events
        return turn.session_id

    return authority, model, agent, say, lambda: resolve_default_chat_session_id_for_instance(
        PersonaInstanceStore(), persona_id="neko", persona_instance_id=agent)


def _lend(submission_id):
    from agent_runtime.install_roots import roots

    path = roots.store_root() / "run_records" / (hashlib.sha256(submission_id.encode()).hexdigest() + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"submission_id": submission_id}), encoding="utf-8")
    return submission_id


def test_only_the_persons_turn_makes_a_chat_the_current_one(seat):
    """Theirs from this computer, lent something or not, and from their phone. Mutations are named in
    ``authority_policy._policy``."""
    authority, _model, _agent, say, current = seat
    first = say()
    assert current() == first
    second = say(submission_id="lent:" + uuid.uuid4().hex)
    assert current() == second
    say(first, identity=_PHONE)
    assert current() == first

    for submission_id, identity in (("sched:s:1", _owner()), ("work:w:1", _owner()), ("dispatch:d1", _AGENT),
                                    ("dispatch:d2", _PEER), ("run:r1", _owner()), ("msg:telegram:1", _owner())):
        say(second, identity=identity, submission_id=_lend(submission_id))
        assert current() == first, submission_id
    say(second, submission_id="discussion:room:1")
    say(second, submission_id=uuid.uuid4().hex, turn_author={"id": "eternia-app", "name": "Eternia", "is_bot": True})
    assert current() == first
    authority.identity = _owner()
    say(second)
    say(first)
    authority.run(_automatic_turn(authority, second))  # a goal's round in the chat the person left
    assert current() == first


def test_the_current_chat_is_written_before_the_model_is_asked(seat):
    """An owner that dies during the reply has it already. The agent's record goes on naming the store its older chats
    are in. Mutation: call it once the turn is over in ``_policy``."""
    from agent_runtime.agents import PersonaInstanceStore

    authority, model, agent, say, current = seat
    head = str(authority.home.parent.parent)
    PersonaInstanceStore().patch_fields(agent, default_chat_session_id="persona_chat_old", chat_head_home=head)
    seen, handler = [], model.server.RequestHandlerClass
    answer = handler.do_POST
    handler.do_POST = lambda request: (seen.append(current()), answer(request))[1]
    try:
        chat = say()
    finally:
        handler.do_POST = answer
    assert seen[0] == chat
    kept = PersonaInstanceStore().get(agent)
    assert (kept.chat_head_home, kept.chat_head_kind) == (head, None)
