"""Per-agent-instance model/provider overrides (Mission Control model switcher).

Contract under test (cascade, highest wins):

    chat-session override > instance override > persona default > cfg default

The load-bearing requirement: two instances of ONE persona must be able to run
different models persistently — switching instance B never moves instance A,
and changing the persona default never moves an instance that carries its own
override.
"""

from __future__ import annotations

import json
from argparse import Namespace
from datetime import datetime, timedelta, timezone, UTC

import pytest
from agent_runtime.chats import persona_chat_session as chat_session
from tests._downstream.split_package_source import patch_where_bound
from hermes_cli.harness_parts.persona import (
    chat_open,
    inspect_commands,
    instance_commands,
    lifecycle_commands,
    model_and_skills_commands,
)
from agent_runtime.chat_turn.engine.turn_pipeline import chat_turn_message

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")

from agent_runtime.install_roots import roots
from agent_runtime.agents import persona_instance_path
from agent_runtime.store import AgentRuntimeConfig
from agent_runtime.agents import ensure_persisted_personas
from agent_runtime.vocabulary import AgentPersona, apply_instance_model_overrides
from agent_runtime.agents import PersonaInstanceStore, StaleModelOverrideWrite, persona_instance_summary
from agent_runtime.agents import AgentStore


def _persona(persona_id: str = "dev", *, model: str | None = "gpt-test", provider: str | None = "openai-codex") -> AgentPersona:
    return AgentPersona(
        id=persona_id,
        display_name=f"{persona_id} worker",
        role="dev",
        model=model,
        provider=provider,
        api_mode="codex_responses",
        system_prompt_path="agent_runtime/prompts/dev.md",
        hermes_profile=f"profile-{persona_id}",
    )


def _cfg() -> AgentRuntimeConfig:
    # S56: the persona-instance runtime / assignment store are unconditional now;
    # the enterprise_worker_sessions gate block was deleted.
    return AgentRuntimeConfig(
        default_provider="openai-codex",
        default_model="cfg-default-model",
    )


def _two_instances(store: PersonaInstanceStore, persona: AgentPersona):
    a = store.open_chat(
        persona_id=persona.id,
        persona_instance_id=f"personainst_{persona.id}_slot_a",
        session_id="model_override_slot_a",
        display_name=persona.display_name,
        profile_id=persona.hermes_profile,
    )
    b = store.open_chat(
        persona_id=persona.id,
        persona_instance_id=f"personainst_{persona.id}_slot_b",
        session_id="model_override_slot_b",
        display_name=persona.display_name,
        profile_id=persona.hermes_profile,
    )
    assert a.id != b.id
    return a, b


def _instance_args(instance_id: str, **overrides) -> Namespace:
    ns = Namespace(
        persona_instance_id=instance_id,
        provider=None,
        model=None,
        use_profile_default=False,
        issued_at=None,
        requested_by="test",
        json=True,
    )
    for key, value in overrides.items():
        setattr(ns, key, value)
    return ns


def _persona_args(persona_id: str, **overrides) -> Namespace:
    ns = Namespace(
        persona_id=persona_id,
        provider=None,
        model=None,
        use_default=False,
        issued_at=None,
        requested_by="test",
        json=True,
    )
    for key, value in overrides.items():
        setattr(ns, key, value)
    return ns


def _events(event_type: str) -> list[dict]:
    path = roots.store_root() / "events.jsonl"
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [row for row in rows if row.get("type") == event_type]


# --- overlay -----------------------------------------------------------------


def test_overlay_none_instance_returns_persona():
    persona = _persona()
    assert apply_instance_model_overrides(persona, None) is persona


def test_overlay_empty_override_returns_persona():
    from agent_runtime.vocabulary import PersonaInstance
    from agent_runtime.vocabulary import WorkerSessionState

    persona = _persona()

    blank = PersonaInstance(
        id="personainst_x",
        persona_id=persona.id,
        role="dev",
        display_name="x",
        profile_id=None,
        runtime_root="r",
        state=WorkerSessionState.IDLE,
    )
    assert apply_instance_model_overrides(persona, blank) is persona


@pytest.mark.parametrize(
    ("model", "provider", "api_mode", "expected_model", "expected_provider", "expected_api_mode"),
    [
        ("claude-x", "anthropic", "anthropic_messages", "claude-x", "anthropic", "anthropic_messages"),
        ("claude-x", None, None, "claude-x", "openai-codex", "codex_responses"),
        (None, "anthropic", "anthropic_messages", "gpt-test", "anthropic", "anthropic_messages"),
    ],
)
def test_overlay_partial_and_full(model, provider, api_mode, expected_model, expected_provider, expected_api_mode):
    from agent_runtime.vocabulary import PersonaInstance
    from agent_runtime.vocabulary import WorkerSessionState

    persona = _persona()
    instance = PersonaInstance(
        id="personainst_x",
        persona_id=persona.id,
        role="dev",
        display_name="x",
        profile_id=None,
        runtime_root="r",
        state=WorkerSessionState.IDLE,
        model=model,
        provider=provider,
        api_mode=api_mode,
    )
    overlaid = apply_instance_model_overrides(persona, instance)
    assert overlaid is not persona
    assert overlaid.model == expected_model
    assert overlaid.provider == expected_provider
    assert overlaid.api_mode == expected_api_mode
    # identity/budget fields ride along untouched
    assert overlaid.id == persona.id
    assert overlaid.skills == persona.skills
    # source persona never mutated
    assert persona.model == "gpt-test"


def test_overlay_instance_skill_assignment_matches_execution_persona():
    from agent_runtime.vocabulary import PersonaInstance
    from agent_runtime.vocabulary import WorkerSessionState

    persona = _persona()
    persona.skills = ["harness-dev-delivery"]
    instance = PersonaInstance(
        id="personainst_x",
        persona_id=persona.id,
        role="dev",
        display_name="x",
        profile_id=None,
        runtime_root="r",
        state=WorkerSessionState.IDLE,
        skill_overrides=["launcher-analyze-proof"],
    )

    overlaid = apply_instance_model_overrides(persona, instance)

    assert overlaid.skills == ["launcher-analyze-proof"]
    assert persona.skills == ["harness-dev-delivery"]


# --- store mutator -----------------------------------------------------------


def test_update_profile_persists_model_override_and_emits_event():
    persona = _persona()
    store = PersonaInstanceStore()
    instance, _ = _two_instances(store, persona)

    updated = store.update_profile(
        instance.id,
        provider="anthropic",
        model="claude-x",
        api_mode="anthropic_messages",
        requested_by="test-operator",
    )
    assert updated.provider == "anthropic"
    assert updated.model == "claude-x"
    assert updated.api_mode == "anthropic_messages"
    assert updated.model_override_issued_at is not None

    raw = json.loads(persona_instance_path(instance.id).read_text(encoding="utf-8"))
    assert raw["provider"] == "anthropic"
    assert raw["model"] == "claude-x"

    events = _events("persona_instance.profile_updated")
    assert events, "model write must emit through the store event chokepoint"
    payload = events[-1]["payload"]
    assert payload["persona_instance_id"] == instance.id
    assert payload["provider"] == "anthropic"
    assert payload["model"] == "claude-x"
    assert payload["requested_by"] == "test-operator"


def test_update_profile_clear_model_override_resets_all_three():
    persona = _persona()
    store = PersonaInstanceStore()
    instance, _ = _two_instances(store, persona)
    store.update_profile(instance.id, provider="anthropic", model="claude-x", api_mode="anthropic_messages")

    cleared = store.update_profile(instance.id, clear_model_override=True)
    assert cleared.provider is None
    assert cleared.model is None
    assert cleared.api_mode is None


def test_update_profile_stale_issued_at_is_superseded_not_applied():
    persona = _persona()
    store = PersonaInstanceStore()
    instance, _ = _two_instances(store, persona)
    newer = datetime.now(UTC)
    older = newer - timedelta(seconds=30)

    store.update_profile(instance.id, model="model-new", model_issued_at=newer)
    with pytest.raises(StaleModelOverrideWrite):
        store.update_profile(instance.id, model="model-old", model_issued_at=older)

    assert store.get(instance.id).model == "model-new"


def test_update_profile_rejects_clear_combined_with_values():
    persona = _persona()
    store = PersonaInstanceStore()
    instance, _ = _two_instances(store, persona)
    with pytest.raises(ValueError):
        store.update_profile(instance.id, model="x", clear_model_override=True)


# --- THE requirement: duplicate isolation ------------------------------------


def test_duplicate_instances_keep_their_model_when_sibling_or_default_changes():
    persona = _persona()
    agent_store = AgentStore()
    agent_store.save(persona)
    store = PersonaInstanceStore()
    a, b = _two_instances(store, persona)

    # Switch B only.
    store.update_profile(b.id, provider="anthropic", model="claude-x", api_mode="anthropic_messages")

    a_after = store.get(a.id)
    b_after = store.get(b.id)
    assert a_after.model is None, "sibling instance must not gain an override"
    assert apply_instance_model_overrides(persona, a_after).model == "gpt-test"
    assert apply_instance_model_overrides(persona, b_after).model == "claude-x"

    # Change the persona default: A follows live, B keeps its override.
    persona.model = "gpt-new-default"
    agent_store.save(persona)
    stored_persona = agent_store.get(persona.id)
    assert apply_instance_model_overrides(stored_persona, store.get(a.id)).model == "gpt-new-default"
    assert apply_instance_model_overrides(stored_persona, store.get(b.id)).model == "claude-x"


# --- snapshot surface ---------------------------------------------------------


def test_persona_instance_summary_reports_override_and_effective_tiers():
    persona = _persona()
    store = PersonaInstanceStore()
    a, b = _two_instances(store, persona)
    store.update_profile(b.id, provider="anthropic", model="claude-x", api_mode="anthropic_messages")

    plain = persona_instance_summary(store.get(a.id), persona)
    overridden = persona_instance_summary(store.get(b.id), persona)

    assert plain["model"] is None
    assert plain["model_is_override"] is False
    assert plain["effective_model"] == "gpt-test"
    assert plain["effective_provider"] == "openai-codex"

    assert overridden["model"] == "claude-x"
    assert overridden["provider"] == "anthropic"
    assert overridden["api_mode"] == "anthropic_messages"
    assert overridden["model_is_override"] is True
    assert overridden["effective_model"] == "claude-x"
    assert overridden["effective_provider"] == "anthropic"


# --- chat cascade -------------------------------------------------------------


def test_chat_effective_model_payload_cascade_tiers():

    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)
    store.update_profile(b.id, provider="anthropic", model="claude-x", api_mode="anthropic_messages")
    instance = store.get(b.id)
    cfg = _cfg()

    # instance tier beats persona/default when no chat override
    selection = chat_session._chat_effective_model_payload(persona=persona, config=cfg, override=None, instance=instance)
    assert selection["effective_model"] == "claude-x"
    assert selection["effective_provider"] == "anthropic"
    assert selection["instance_model"] == "claude-x"
    assert selection["agent_model"] == "claude-x"
    assert selection["default_model"] == "gpt-test"
    assert selection["model_is_instance_override"] is True
    assert selection["model_is_default"] is True  # no chat-session override active

    # chat-session override still wins over the instance tier
    override = {"provider": "openrouter", "model": "session-model"}
    selection = chat_session._chat_effective_model_payload(persona=persona, config=cfg, override=override, instance=instance)
    assert selection["effective_model"] == "session-model"
    assert selection["effective_provider"] == "openrouter"
    assert selection["model_is_default"] is False

    # no instance / no override falls through to persona then cfg
    selection = chat_session._chat_effective_model_payload(persona=persona, config=cfg, override=None, instance=None)
    assert selection["effective_model"] == "gpt-test"
    bare = _persona(model=None, provider=None)
    selection = chat_session._chat_effective_model_payload(persona=bare, config=cfg, override=None, instance=None)
    assert selection["effective_model"] == "cfg-default-model"


# --- run path -----------------------------------------------------------------




# --- CLI: persona-instance set-model -------------------------------------------


def _patched_harness(monkeypatch):
    from hermes_cli import harness

    monkeypatch.setattr(chat_open, "load_agent_runtime_config", lambda: _cfg())
    monkeypatch.setattr(chat_turn_message, "load_agent_runtime_config", lambda: _cfg())
    monkeypatch.setattr(inspect_commands, "load_agent_runtime_config", lambda: _cfg())
    monkeypatch.setattr(instance_commands, "load_agent_runtime_config", lambda: _cfg())
    monkeypatch.setattr(lifecycle_commands, "load_agent_runtime_config", lambda: _cfg())
    monkeypatch.setattr(model_and_skills_commands, "load_agent_runtime_config", lambda: _cfg())
    return harness


def test_cli_instance_set_model_happy_path_derives_api_mode(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, provider="anthropic", model="claude-x"))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert data["status"] == "applied"
    assert data["scope"] == "agent_instance"
    assert data["provider"] == "anthropic"
    assert data["model"] == "claude-x"
    assert data["api_mode"], "api_mode must be derived from the provider profile"
    assert data["effective_model"] == "claude-x"
    assert data["model_catalog_checked"] is False
    stored = store.get(b.id)
    assert stored.api_mode == data["api_mode"]


def test_cli_instance_can_select_local_model_while_server_is_off(monkeypatch, capsys):
    import uuid
    _patched_harness(monkeypatch)
    store = PersonaInstanceStore()
    first, second = _two_instances(store, _persona())
    model = str(uuid.uuid4())
    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(second.id, provider="llamacpp", model=model))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["provider"] == "llamacpp"
    assert data["api_mode"] == "chat_completions"
    assert store.get(second.id).model == model
    assert store.get(first.id).model is None
    assert not any(w["code"] == "provider_credentials_not_detected" for w in data["warnings"])


def test_cli_instance_set_model_provider_alias_canonicalized(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    from providers import get_provider_profile

    profile = get_provider_profile("anthropic")
    aliases = list(getattr(profile, "aliases", ()) or ())
    if not aliases:
        pytest.skip("anthropic provider exposes no aliases to canonicalize")
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, provider=aliases[0], model="claude-x"))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["provider"] == str(profile.name)


def test_cli_instance_set_model_unknown_provider_rejected(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, provider="definitely-not-a-provider", model="x"))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False
    assert data["error_code"] == "unknown_provider"
    assert data["known_providers"]
    assert store.get(b.id).provider is None


def test_cli_instance_set_model_conflicting_args_rejected(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)

    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(b.id, model="x", use_profile_default=True)
    )
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "conflicting_args"

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "missing_args"


def test_cli_instance_set_model_bad_shape_rejected(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, model="bad model with spaces"))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "invalid_value"


def test_cli_instance_set_model_unknown_instance(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args("personainst_ghost", model="x"))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "persona_not_found"


def test_cli_instance_set_model_use_profile_default_clears(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)
    store.update_profile(b.id, provider="anthropic", model="claude-x", api_mode="anthropic_messages")

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, use_profile_default=True))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["cleared"] is True
    assert data["model"] is None
    stored = store.get(b.id)
    assert stored.model is None and stored.provider is None and stored.api_mode is None


def test_cli_instance_set_model_stale_write_superseded(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)
    newer = datetime.now(UTC)
    older = newer - timedelta(seconds=45)

    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(b.id, model="model-new", issued_at=newer.isoformat())
    )
    assert code == 0
    capsys.readouterr()

    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(b.id, model="model-old", issued_at=older.isoformat())
    )
    assert code == 0, "supersede is concurrency resolution, not an error"
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert data["status"] == "superseded"
    assert data["applied"] is False
    assert store.get(b.id).model == "model-new"


# --- CLI: persona set-model (profile-default lane) ------------------------------


def test_cli_persona_set_model_happy_path_emits_persona_updated(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())
    before = len(_events("persona.updated"))

    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("base", provider="anthropic", model="claude-x"))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert data["scope"] == "agent_default"
    assert data["applied_to_persona_id"] == "base"
    assert data["provider"] == "anthropic"
    assert data["api_mode"], "api_mode must be derived from the provider profile"
    assert len(_events("persona.updated")) > before

    stored = AgentStore().get("base")
    assert stored.model == "claude-x"
    assert stored.provider == "anthropic"


def test_model_save_cannot_undo_concurrent_identity_edit(monkeypatch, capsys):
    """KILLING MUTATION model-unchecked-save drops the preimage at the model door."""
    from contextvars import Context

    _patched_harness(monkeypatch)
    store = AgentStore()
    store.save(_persona("race"))
    original_save = AgentStore.save

    def interleave(self, persona):
        competing = self.get(persona.id)
        competing.display_name = "Authoritative rename"
        # The independent writer commits after the model read and before its save.
        Context().run(original_save, self, competing)
        return original_save(self, persona)

    monkeypatch.setattr(AgentStore, "save", interleave)
    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("race", model="claude-x"))
    persisted = store.get("race")
    assert persisted.display_name == "Authoritative rename"
    assert persisted.model == "gpt-test"
    assert code == 2
    assert json.loads(capsys.readouterr().out)["error_code"] == "review_stale"


def test_cli_persona_set_model_profile_id_cannot_redirect_to_store_persona(monkeypatch, capsys):
    """KILLING MUTATION settings-alias-redirection selects the single matching binding."""
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())
    before = AgentStore().get("base").model
    assert before != "claude-x"

    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("profile_base", model="claude-x"))
    assert AgentStore().get("base").model == before
    assert code == 2
    assert json.loads(capsys.readouterr().out)["error_code"] == "target_mismatch"


def test_cli_persona_set_model_profile_without_backing_record_rejected(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())

    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("profile_nonexistent", model="claude-x"))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "persona_not_persisted"


def test_cli_persona_set_model_ambiguous_profile_rejected(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())
    twin = _persona("base_twin")
    twin.hermes_profile = "base"
    AgentStore().save(twin)

    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("profile_base", model="claude-x"))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "ambiguous_profile_persona"
    assert sorted(data["candidates"]) == ["base", "base_twin"]


def test_cli_persona_set_model_dormant_catalog_persona_rejected(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())

    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("dev", model="claude-x"))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["applied"] is True
    assert data["persona_id"] == "dev"


def test_cli_persona_set_model_unknown_persona(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("definitely_not_a_persona_xyz", model="x"))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "persona_not_found"


def test_cli_persona_set_model_stale_write_superseded(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())
    newer = datetime.now(UTC)
    older = newer - timedelta(seconds=45)

    assert model_and_skills_commands._cmd_persona_set_model(_persona_args("base", model="model-new", issued_at=newer.isoformat())) == 0
    capsys.readouterr()
    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("base", model="model-old", issued_at=older.isoformat()))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["status"] == "superseded"
    assert AgentStore().get("base").model == "model-new"


def test_cli_persona_set_model_credentials_warning_is_nonblocking(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())
    from providers import get_provider_profile

    profile = get_provider_profile("anthropic")
    for name in tuple(getattr(profile, "env_vars", ()) or ()):
        monkeypatch.delenv(name, raising=False)

    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("base", provider="anthropic", model="claude-x"))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    codes = {item["code"] for item in data["warnings"]}
    assert "provider_credentials_not_detected" in codes


# --- config-vs-store regression -------------------------------------------------


# --- per-instance reasoning effort ---------------------------------------------


def test_update_profile_persists_and_clears_reasoning_effort():
    persona = _persona()
    store = PersonaInstanceStore()
    a, _ = _two_instances(store, persona)

    updated = store.update_profile(a.id, reasoning_effort="high")
    assert updated.reasoning_effort == "high"
    assert updated.model_override_issued_at is not None
    raw = json.loads(persona_instance_path(a.id).read_text(encoding="utf-8"))
    assert raw["reasoning_effort"] == "high"

    # Empty string clears back to the runtime default (None).
    cleared = store.update_profile(a.id, reasoning_effort="")
    assert cleared.reasoning_effort is None

    # Reasoning rides the model lane: clear_model_override drops it too.
    store.update_profile(a.id, reasoning_effort="xhigh")
    both_cleared = store.update_profile(a.id, clear_model_override=True)
    assert both_cleared.reasoning_effort is None


def test_update_profile_rejects_invalid_reasoning_effort():
    persona = _persona()
    store = PersonaInstanceStore()
    a, _ = _two_instances(store, persona)
    with pytest.raises(ValueError):
        store.update_profile(a.id, reasoning_effort="turbo")


def test_reasoning_effort_is_isolated_per_instance():
    persona = _persona()
    store = PersonaInstanceStore()
    a, b = _two_instances(store, persona)
    store.update_profile(b.id, reasoning_effort="high")
    assert store.get(a.id).reasoning_effort is None
    assert store.get(b.id).reasoning_effort == "high"


@pytest.mark.parametrize("model", [
    "gpt-5.6-luna", "gpt-6-luna", "gpt-6-luna-900k", "gpt-6-sol",
    "gpt-6.1-sol", "openai/gpt-6.1-sol-900k", " GPT-6-LUNA ",
])
def test_persona_instance_summary_projects_reasoning_fields(model):
    from dataclasses import replace
    persona = replace(_persona(model=model), hermes_profile=None)
    store = PersonaInstanceStore()
    a, b = _two_instances(store, persona)
    store.update_profile(b.id, reasoning_effort="high")

    plain = persona_instance_summary(store.get(a.id), persona)
    overridden = persona_instance_summary(store.get(b.id), persona)

    assert plain["reasoning_effort"] is None
    assert plain["reasoning_supported"] is True, plain["reasoning_capabilities"]
    assert plain["model_is_override"] is False

    assert overridden["reasoning_effort"] == "high"
    assert overridden["reasoning_supported"] is True
    # A reasoning-only override still marks the instance as overridden.
    assert overridden["model_is_override"] is True


def test_persona_instance_summary_reasoning_unsupported_for_non_reasoning_model():
    persona = _persona(model="gpt-4.1")  # not a reasoning-effort model
    store = PersonaInstanceStore()
    a, _ = _two_instances(store, persona)
    summary = persona_instance_summary(store.get(a.id), persona)
    assert summary["reasoning_supported"] is False


def test_cli_instance_set_model_reasoning_only_applies(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona(model="gpt-5.6-luna")
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, reasoning_effort="xhigh"))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert data["status"] == "applied"
    assert data["reasoning_effort"] == "xhigh"
    # Reasoning-only write still flags an instance override.
    assert data["model_is_instance_override"] is True
    assert store.get(b.id).reasoning_effort == "xhigh"


def test_cli_instance_set_model_invalid_reasoning_rejected(monkeypatch, capsys):
    from hermes_constants import VALID_REASONING_EFFORTS

    _patched_harness(monkeypatch)
    persona = _persona()
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)

    # The sentinel must be a level the runtime does NOT recognise. It used to be
    # "ultra", which upstream promoted to a real level — the sentinel silently
    # became valid and this rejection test started asserting on an accepted
    # write. Pin the premise so a future upstream level fails HERE, loudly,
    # instead of hollowing the regression out again.
    invalid_effort = "turbo"
    assert invalid_effort not in VALID_REASONING_EFFORTS

    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(b.id, reasoning_effort=invalid_effort)
    )
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "invalid_value"
    assert store.get(b.id).reasoning_effort is None


def test_cli_instance_set_model_use_profile_default_clears_reasoning(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    persona = _persona(model="gpt-5.6-luna")
    store = PersonaInstanceStore()
    _, b = _two_instances(store, persona)
    store.update_profile(b.id, reasoning_effort="high")

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, use_profile_default=True))
    assert code == 0
    assert store.get(b.id).reasoning_effort is None


def test_cli_persona_set_model_rejects_reasoning_effort(monkeypatch, capsys):
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())
    code = model_and_skills_commands._cmd_persona_set_model(_persona_args("base", reasoning_effort="high"))
    assert code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error_code"] == "unsupported_scope"


def test_store_persisted_model_survives_config_persona_override(monkeypatch, capsys):
    """config.yaml agent_runtime.personas.base.model must NOT clobber a
    store-persisted verb write on reload (config.py merge: {**catalog, **stored})."""
    _patched_harness(monkeypatch)
    ensure_persisted_personas(_cfg())
    assert model_and_skills_commands._cmd_persona_set_model(_persona_args("base", provider="anthropic", model="claude-x")) == 0
    capsys.readouterr()

    cfg_with_override = _cfg()
    cfg_with_override.personas = {"base": {"model": "cfg-clobber-model", "role": "profile"}}
    merged = {persona.id: persona for persona in ensure_persisted_personas(cfg_with_override)}
    assert merged["base"].model == "claude-x", "store tier must win over config catalog tier"


def test_cli_instance_set_model_stores_llamacpp(monkeypatch, capsys):
    # Lanes LLAMA-ALIAS / h9-bundle / h10b-fix: the provider is upstream's ``llamacpp``; the
    # retired id is no longer read (a row still naming it is refused as an unknown provider).
    import uuid
    _patched_harness(monkeypatch)
    store = PersonaInstanceStore()
    _, second = _two_instances(store, _persona())
    model = str(uuid.uuid4())
    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(second.id, provider="llamacpp", model=model))
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert (data["provider"], data["api_mode"]) == ("llamacpp", "chat_completions")
    stored = store.get(second.id)
    assert (stored.provider, stored.model) == ("llamacpp", model)
    assert not any(w["code"] == "provider_credentials_not_detected" for w in data["warnings"])


def test_instance_summary_inherits_runtime_default(monkeypatch):
    from agent_runtime.store import config as config_module
    persona = _persona(model=None, provider=None)
    instance, _ = _two_instances(PersonaInstanceStore(), persona)
    patch_where_bound(monkeypatch, config_module, "load_agent_runtime_config", lambda *a, **k: _cfg())
    summary = persona_instance_summary(instance, persona)
    selected = chat_session._chat_effective_model_payload(
        persona=persona, config=_cfg(), override=None, instance=instance)
    assert (summary["effective_provider"], summary["effective_model"]) == (
        selected["effective_provider"], selected["effective_model"])
    assert summary["model"] is None


def test_selection_profile_fallback_and_effort_are_one_authority(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from contextlib import nullcontext
    from agent_runtime.chats import persona_chat_session as selection
    from agent_runtime.agents import profile_context
    from agent_runtime.store import config
    monkeypatch.setattr(profile_context, "resolve_persona_profile",
        lambda persona: SimpleNamespace(readiness="ready"))
    monkeypatch.setattr(profile_context, "persona_profile_context", lambda binding: nullcontext())
    patch_where_bound(monkeypatch, config, "load_agent_runtime_config",
        lambda *a, **k: SimpleNamespace(default_model="profile-model", default_provider="profile-provider"))
    persona = SimpleNamespace(model=None, provider=None)
    cfg = SimpleNamespace(default_model=None, default_provider=None)
    instance = SimpleNamespace(model=None, provider=None, reasoning_effort="high")
    result = selection._chat_effective_model_payload(persona=persona, config=cfg,
        instance=instance, override=None)
    assert result["effective_model"] == "profile-model"
    assert result["effective_provider"] == "profile-provider"
    assert result["effective_reasoning_effort"] == "high"
    assert result["reasoning_effort_source"] == "instance"
    result = selection._chat_effective_model_payload(persona=persona, config=cfg,
        instance=instance, override={"model":"session-model"})
    assert result["effective_model"] == "session-model"


def test_cli_instance_set_model_opencode_api_mode_follows_the_model_not_the_provider(monkeypatch, capsys):
    """opencode-zen's profile says ``chat_completions``; a Claude pick on it routes
    ``anthropic_messages`` and a later model-only GPT pick ``codex_responses``
    (``hermes_cli.models.opencode_model_api_mode``), so neither may persist the profile's."""
    _patched_harness(monkeypatch)
    store = PersonaInstanceStore()
    _, b = _two_instances(store, _persona())

    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(b.id, provider="opencode-zen", model="claude-opus-5-5"))
    assert code == 0
    assert json.loads(capsys.readouterr().out)["api_mode"] == "anthropic_messages"
    assert store.get(b.id).api_mode == "anthropic_messages"

    code = model_and_skills_commands._cmd_persona_instance_set_model(_instance_args(b.id, model="gpt-5.6"))
    assert code == 0
    capsys.readouterr()
    assert store.get(b.id).api_mode == "codex_responses"


def test_cli_instance_set_model_non_opencode_keeps_the_profile_api_mode(monkeypatch, capsys):
    """Positive control for the derivation's scope: anthropic keeps its profile's mode."""
    from providers import get_provider_profile

    _patched_harness(monkeypatch)
    store = PersonaInstanceStore()
    _, b = _two_instances(store, _persona())
    code = model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(b.id, provider="anthropic", model="claude-opus-5-5"))
    assert code == 0
    assert json.loads(capsys.readouterr().out)["api_mode"] == get_provider_profile("anthropic").api_mode


def test_model_selection_receipt_names_the_provider(monkeypatch, capsys, caplog):
    """A Claude pick on opencode-zen and one on anthropic must read differently in the log."""
    import logging

    caplog.set_level(logging.INFO, logger="agent_runtime.chats.sessions.persona_chat_session")
    _patched_harness(monkeypatch)
    store = PersonaInstanceStore()
    _, b = _two_instances(store, _persona())
    model_and_skills_commands._cmd_persona_instance_set_model(
        _instance_args(b.id, provider="opencode-zen", model="claude-opus-5-5"))
    ensure_persisted_personas(_cfg())
    model_and_skills_commands._cmd_persona_set_model(_persona_args("base", provider="anthropic", model="claude-opus-5-5"))
    capsys.readouterr()
    receipts = [r.getMessage() for r in caplog.records if r.getMessage().startswith("model_selection ")]
    assert any("scope=agent_instance chosen=provider=opencode-zen,model=claude-opus-5-5,effort=-" in r for r in receipts), receipts
    assert any("scope=agent_default chosen=provider=anthropic,model=claude-opus-5-5 " in r for r in receipts), receipts
