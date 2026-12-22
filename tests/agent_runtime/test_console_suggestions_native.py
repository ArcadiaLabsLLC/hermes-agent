"""Real native persistence and dispatcher controls; no provider or persona run."""

from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage
from contextlib import closing
import time

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.install_roots import roots
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_views import validate_operator_conversation
from agent_runtime.console import ConsoleSuggestions
from tests._downstream.state_db_scope import open_test_store
from agent_runtime.serve_process.suggestion_wiring import suggestion_install_id


@pytest.fixture
def native(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(home / "runtime"))
    install = ensure_install_identity(roots.store_root()).install_id
    instance = "personainst_builder"
    session = f"persona_chat_{instance}_123456abcdef"
    PersonaInstanceStore().write(PersonaInstance(id=instance, persona_id="builder", role="builder",
        display_name="Persona", runtime_root=str(roots.store_root()),
        workspace_id="ws", default_chat_session_id=session))
    scope = "a" * 64
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.sessions.create(
            NewSession(session_id=session, source="mission_chat", model_config={"client_scope": scope})
        )
        db.messages.append(
            session, NewMessage(platform_message_id="message", role="user", content="Explain [foo].")
        )
        db.messages.append(
            session,
            NewMessage(
                platform_message_id="message:assistant:0", role="assistant", content="Here is the explanation."
            ),
        )
    target = dict(install_id=install, workspace_id="ws", persona_id="builder", persona_instance_id=instance,
        session_id=session, client_scope=scope)
    return home, target


def _journal_turn(session):
    """The turn as the old engine's journal keeps it."""
    from agent_runtime.chat_turn import transition_mission_chat_turn

    transition_mission_chat_turn(session_id=session, client_message_id="message", turn_id="turn", state="projected", elements=[],
        metadata={"pending_user_message": "Explain [foo].\n[Image attached: /private/image.png]",
                  "stored_reply": "Here is the explanation.", "native_committed": True, "projection_committed": True})


def test_native_context_is_owner_checked(native):
    from agent_runtime.chats import suggestion_context

    home, target = native
    _journal_turn(target["session_id"])
    result = suggestion_context(target)
    assert "reason" not in result, result
    assert "messages" not in result and "image.png" not in str(result)
    with pytest.raises(Exception, match="conversation_owner_changed"):
        suggestion_context({**target, "client_scope": "b" * 64})
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.messages.append(
            target["session_id"],
            NewMessage(platform_message_id="new", role="user", content="New uncommitted input"),
        )
    assert suggestion_context(target)["reason"] == "source_ineligible"


def test_pending_manual_control_and_expired_turn_are_ineligible(native):
    from agent_runtime.chats import suggestion_context
    from tests.agent_runtime.chat_seed import ask

    _, target = native
    _journal_turn(target["session_id"])
    assert suggestion_context(target, now=time.time() + 90000)["reason"] == "expired"
    ask(target["session_id"], instance_id=target["persona_instance_id"])
    assert suggestion_context(target)["reason"] == "manual_confirmation_required"


@pytest.fixture
def ask_service(native):
    home, target = native
    service = ConsoleSuggestions(home, install_id=suggestion_install_id, validate=validate_operator_conversation)
    context = serve_rpc.RpcContext(emit=lambda frame: None, console_suggestions=lambda: service)
    yield lambda method, **changed: serve_rpc.handle_request(
        dict(jsonrpc="2.0", id="test", method=method, params={**target, **changed}), context)
    service.close()


def test_a_chats_suggestion_is_off_at_first_and_its_owners(native, ask_service):
    home, _ = native
    read = "runtime.operator.conversation.suggestions.read"
    assert ask_service(read)["result"]["state"] == "disabled"
    assert not (home / "state" / "console_suggestions.sqlite3").exists()
    settings = "runtime.console_suggestions.settings"
    revision = ask_service(settings + ".get")["result"]["settings_revision"]
    ask_service(settings + ".set", expected_revision=revision, mode="auto")
    assert ask_service(read)["result"]["state"] != "disabled"
    denied = ask_service(read, client_scope="b" * 64)
    assert denied["error"]["data"]["reason"] == "conversation_owner_changed", denied


def test_settings_are_off_at_first_and_change_only_from_their_last_revision(native, ask_service):
    """MUTATION: skip the revision check in ``SuggestionSettings.write`` and the stale write goes through."""
    _, target = native
    prefix = "runtime.console_suggestions.settings"
    result = ask_service(prefix + ".get")
    assert "result" in result, result
    settings = result["result"]
    assert settings["enabled"] is False and settings["install_id"] == target["install_id"]
    seen = {"expected_revision": settings["settings_revision"]}
    assert ask_service(prefix + ".set", **seen, cooldown_seconds=-1)["error"]["code"] == -32602
    changed = ask_service(prefix + ".set", **seen, mode="auto")
    assert changed["result"]["enabled"] is True, changed
    assert ask_service(prefix + ".set", **seen, mode="off")["error"]["data"]["reason"] == "stale_revision"
    assert ask_service(prefix + ".get", install_id="other")["error"]["data"]["reason"] == "installation_changed"
