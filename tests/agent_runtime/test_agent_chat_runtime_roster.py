"""An agent request resolves the head's roster, never its sender's execution profile, and goes to its target's."""

from agent_runtime.chats import add_instance
import json
from pathlib import Path

import pytest

from tests.agent_runtime.asking_agent import asker, recorded_owner  # noqa: F401  (fixtures)
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.agents import persona_profile_context
from agent_runtime.install_roots import PersonaProfileBinding, get_hermes_head_home, hermes_head_home_is_authoritative
from hermes_cli.config import atomic_config_replace, atomic_config_write
from hermes_constants import get_hermes_home
from tools.agent_chat_tool import agent_chat_open, agent_chat_threads


@pytest.fixture
def relay_runtime(tmp_path, monkeypatch):
    root = tmp_path / ".hermes"
    head = root / "profiles" / "base"
    homes = {
        name: root / "profiles" / name for name in ("sender_a", "sender_b", "receiver")
    }
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(head))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    # Only the runtime head declares the target. Sender B deliberately declares
    # an unrelated persona: reading its roster must not materialize that agent.
    for home in (head, *homes.values()):
        home.mkdir(parents=True)
        atomic_config_write(home / "config.yaml", {"toolsets": []})
    # The two seeds below REPLACE the bare config written above (dropping its
    # ``toolsets`` key on purpose), so they say so: atomic_config_write refuses
    # a write that deletes a key by omission.
    atomic_config_replace(
        head / "config.yaml",
        {
            "agent_runtime": {
                "personas": {
                    "dev": {
                        "display_name": "Runtime Developer",
                        "role": "developer",
                        "hermes_profile": "receiver",
                    }
                }
            },
        },
    )
    # The target's model is held by its profile (owner 2026-12-20), never by the persona.
    atomic_config_write(
        homes["receiver"] / "config.yaml",
        {"toolsets": [], "model": {"default": "head-model", "provider": "test-provider"}},
    )
    atomic_config_replace(
        homes["sender_b"] / "config.yaml",
        {
            "agent_runtime": {
                "personas": {"sender_only": {"display_name": "Not a runtime target"}}
            },
        },
    )
    store = PersonaInstanceStore()
    siblings = [
        add_instance(store, persona_id="dev", placement_id=f"dev_agent_{n}")
        for n in (1, 2)
    ]
    return head, homes, store, siblings


@pytest.fixture
def stored_dev(relay_runtime):
    """The head's agent in its store too: the session owner has no chat for one only its config declares."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona

    AgentStore().save(AgentPersona(id="dev", display_name="Runtime Developer", role="developer", hermes_profile="receiver"))


def _sender_scope(name, homes):
    return persona_profile_context(
        PersonaProfileBinding(
            persona_id=f"profile:{name}",
            hermes_profile=name,
            profile_home=homes[name],
            readiness="ready",
            summary="test sender",
        )
    )


def test_a_request_from_any_profile_uses_the_heads_roster_and_each_sibling_has_its_own_thread(relay_runtime, stored_dev, asker):  # noqa: F811
    head, homes, _store, siblings = relay_runtime
    for sender, target in zip(("sender_a", "sender_b"), siblings):
        with _sender_scope(sender, homes):
            assert "dev" not in load_agent_runtime_config().personas
            personas = {row["persona_id"] for row in json.loads(agent_chat_threads())["threads"]}
            assert "dev" in personas and "sender_only" not in personas
            result = asker.send(target.id)
            assert result["ok"], result
            opened = json.loads(agent_chat_open(persona_id=target.id, session_id=result["session_id"]))
            assert (opened["ok"], opened["session_id"], opened["handle"]) == (True, result["session_id"], target.id)
            assert (get_hermes_home(), get_hermes_head_home()) == (homes[sender], head)
        assert get_hermes_home() == head
    requests = asker.requests()
    assert [(request["agent"], request["home"]) for request in requests] == [
        (target.id, homes["receiver"]) for target in siblings]
    assert len({request["session_id"] for request in requests}) == 2


def test_head_scope_keeps_target_and_relay_refusals(relay_runtime, stored_dev, asker, monkeypatch):  # noqa: F811
    head, homes, store, siblings = relay_runtime
    original_sessions = {
        target.id: target.default_chat_session_id for target in siblings
    }
    with _sender_scope("sender_a", homes):
        unknown = asker.send("not_a_runtime_persona")
        assert not unknown["ok"] and unknown["error_kind"] == "not_here"
        ambiguous = asker.send("dev")
        assert not ambiguous["ok"] and ambiguous["error_kind"] == "ambiguous_target"
        assert {row["persona_instance_id"] for row in ambiguous["candidates"]} == {
            target.id for target in siblings
        }
        with asker.in_a_turn("dev"):
            cycle = asker.send(siblings[0].id)
        assert not cycle["ok"] and cycle["error_kind"] == "relay_cycle"
        remote = asker.send("@another-install/dev")
        assert not remote["ok"]
        monkeypatch.setenv("HERMES_AGENT_CHAT_SCOPE", "off")
        disabled = asker.send(siblings[0].id)
        assert not disabled["ok"] and "disabled" in disabled["error"]
        assert get_hermes_home() == homes["sender_a"]
        assert get_hermes_head_home() == head
    assert asker.sent_nothing()
    assert {
        target.id: store.get(target.id).default_chat_session_id for target in siblings
    } == original_sessions


def test_plain_head_caller_keeps_ambiguity_and_exact_handle_admission(relay_runtime, stored_dev, asker, monkeypatch):  # noqa: F811
    head, _homes, _store, siblings = relay_runtime
    monkeypatch.delenv("HERMES_HEAD_HOME")
    assert get_hermes_home() == head
    assert not hermes_head_home_is_authoritative()

    ambiguous = asker.send("dev")
    assert ambiguous["error_kind"] == "ambiguous_target"
    assert {row["persona_instance_id"] for row in ambiguous["candidates"]} == {
        target.id for target in siblings
    }
    assert asker.sent_nothing()
    for target in siblings:
        result = asker.send(target.id)
        assert result["ok"], result
    assert [request["agent"] for request in asker.requests()] == [target.id for target in siblings]
    assert get_hermes_home() == head
    assert not hermes_head_home_is_authoritative()


def test_a_real_agent_request_uses_head_roster_and_keeps_sibling_threads_distinct(relay_runtime, monkeypatch):
    """The old engine's. HOLD: on the session owner a repeat with ``new_session=False`` does not go on in the thread the
    first request opened, and an agent only the head's config declares cannot be asked."""
    from agent_runtime.chat_turn import AgentRunResult, ProfileAgentRunner
    from tests.agent_runtime._delivery_queue import a_lane_that_takes_the_answer_back, delivered
    from tools.registry import registry

    head, homes, store, siblings = relay_runtime
    root, executed = "persona_chat_personainst_alice_aaaaaaaaaaaa", []

    def model_run(self, request):
        executed.append(request)
        assert (get_hermes_home(), request.profile, request.model) == (head, "receiver", "head-model")
        return AgentRunResult(final_response="Target acknowledged", session_id=request.session_id,
                              provider=request.provider, model=request.model, base_url=None, messages=[])

    def _send(target, **kwargs):
        handle = json.loads(registry.get_entry("agent_chat_send").handler(
            {"target": target, "message": "Please acknowledge", **kwargs}, session_id=root))
        (reply,) = delivered(root)
        return {"ok": reply["state"] == "completed", "session_id": handle["session_id"]}

    monkeypatch.setattr(ProfileAgentRunner, "run", model_run)
    next(a_lane_that_takes_the_answer_back(monkeypatch, root, ("alice", "personainst_alice")))
    sessions = {}
    for sender, target in zip(
        ("sender_a", "sender_b", "sender_a"), (siblings[0], siblings[1], siblings[0])
    ):
        with _sender_scope(sender, homes):
            assert "dev" not in load_agent_runtime_config().personas
            roster = json.loads(agent_chat_threads())
            assert any(row["persona_id"] == "dev" for row in roster["threads"])
            assert not any(
                row["persona_id"] == "sender_only" for row in roster["threads"]
            )
            result = _send(target.id, new_session=False)
            assert result["ok"], result
            session = result["session_id"]
            assert session == store.get(target.id).default_chat_session_id
            if target.id in sessions:
                assert session == sessions[target.id]
            sessions[target.id] = session
            opened = json.loads(
                agent_chat_open(persona_id=target.id, session_id=session)
            )
            assert opened["ok"], opened
            assert opened["session_id"] == session
            assert opened["handle"] == target.id
            assert get_hermes_home() == homes[sender]
            assert get_hermes_head_home() == head
        assert get_hermes_home() == head
    assert len(set(sessions.values())) == 2
    assert len(executed) == 3
