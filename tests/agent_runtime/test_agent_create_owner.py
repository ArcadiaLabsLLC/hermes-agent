"""Creation must join the existing native owner, never adopt legacy history.

Kill mutation: omit client_scope at the existing add_instance call. The
SessionDB read then fails, despite a good ack.
"""

from agent_runtime.upstream_doors import session_record_row
from contextlib import closing
import os

import pytest

from agent_runtime.install_roots import roots
from agent_runtime.agents import perform_agent_place
from tests.serve_authority import authorized_verb
perform_agent_place = authorized_verb(perform_agent_place, "runtime.agent.place")
from agent_runtime.chats import validate_conversation_access
from agent_runtime.chats import ConversationOwnerError, session_client_scope
from agent_runtime.install_roots import ensure_install_identity
from tests.agent_runtime.chat_seed import chat_store
from tests.agent_runtime.test_agent_create_service import qa_persona, _seed_workspace, _params, _reservation_record  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def authoritative_head(monkeypatch):
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])


def test_created_default_chat_uses_the_native_owner(qa_persona):
    _seed_workspace()
    ensure_install_identity(roots.store_root())
    owner = "a" * 64
    params = _params(client_scope=owner, placement_id="qa_owned_agent_2")
    outcome = perform_agent_place(params)
    assert outcome.refusal is None
    result = outcome.result
    session = result["default_chat_session_id"]
    with closing(chat_store()) as db:
        assert session_client_scope(session_record_row(db, session)) == owner
    target = dict(install_id=ensure_install_identity(roots.store_root()).install_id,
                  workspace_id=params["workspace_id"], persona_id="qa", persona_instance_id=result["persona_instance_id"],
                  session_id=session, client_scope=owner)
    validate_conversation_access(target)
    with pytest.raises(ConversationOwnerError, match="conversation_owner_changed"):
        validate_conversation_access({**target, "client_scope": "b" * 64})
    receipt = _reservation_record(params["idempotency_key"])
    replay = perform_agent_place(params)
    assert replay.result["idempotent_replay"] is True
    assert replay.result["client_scope"] == owner
    assert _reservation_record(params["idempotency_key"]) == receipt
    for scope in ("b" * 64, None):
        refused = perform_agent_place({**params, "client_scope": scope} if scope else
                                      {k: v for k, v in params.items() if k != "client_scope"})
        assert refused.refusal is not None
        assert _reservation_record(params["idempotency_key"]) == receipt


def test_a_created_chats_suggestions_are_its_accounts_alone(qa_persona):
    from agent_runtime.chats import suggestion_context

    _seed_workspace()
    params = _params(client_scope="a" * 64, placement_id="qa_suggested_agent_2")
    result = perform_agent_place(params).result
    target = dict(install_id=ensure_install_identity(roots.store_root()).install_id,
                  workspace_id=params["workspace_id"], persona_id="qa", persona_instance_id=result["persona_instance_id"],
                  session_id=result["default_chat_session_id"], client_scope="a" * 64)
    assert suggestion_context(target)["reason"] == "turn_active"
    with pytest.raises(Exception, match="conversation_owner_changed"):
        suggestion_context({**target, "client_scope": "b" * 64})


def test_scoped_replay_cannot_adopt_legacy_default_chat(qa_persona):
    _seed_workspace()
    params = _params(placement_id="qa_legacy_agent_2")
    original = perform_agent_place(params).result
    assert perform_agent_place({**params, "client_scope": "a" * 64}).refusal is not None
    with closing(chat_store()) as db:
        assert session_client_scope(session_record_row(db, original["default_chat_session_id"])) is None
