"""Provider definitions stay shared; preferences and tool configuration stay local."""
from agent_runtime.providers.configuration import provider_configuration
from agent_runtime.runtime_config import configuration_at
from tests.agent_runtime.test_shared_provider_credentials import bound


def test_shared_custom_provider_resolves_without_copying_profile_config(tmp_path, monkeypatch):
    from hermes_cli.config import load_config
    from hermes_cli.inventory import load_picker_context
    from hermes_cli.model_switch import _scoped_key_env
    from hermes_cli.runtime_provider import resolve_runtime_provider
    from agent.credential_pool import custom_provider_pool_key_candidates

    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    owners = [tmp_path / name for name in ("owner-a", "owner-b")]
    profile = tmp_path / "agent"
    profile.mkdir()
    path = profile / "config.yaml"
    path.write_text('model: {default: agent-model, provider: custom:shared}\n'
                    'terminal: {backend: docker}\n', encoding="utf-8")
    original = path.read_bytes()
    for owner in owners:
        owner.mkdir()
        (owner / ".env").write_text(f"PRIVATE_LLM_KEY=synthetic-{owner.name}\n", encoding="utf-8")
        (owner / "config.yaml").write_text(
            'model: {default: owner-model, provider: custom:shared}\n'
            'terminal: {backend: local}\n'
            'providers:\n  shared:\n    name: Shared\n'
            '    base_url: https://example.invalid/v1\n    key_env: PRIVATE_LLM_KEY\n'
            '    models: [agent-model, owner-model]\n    discover_models: false\n', encoding="utf-8")
    for owner in (owners[0], owners[1], owners[0]):
        with bound(profile, owner):
            config = provider_configuration(load_config())
            assert config["terminal"]["backend"] == "docker"
            assert config["model"]["default"] == "agent-model"
            context = load_picker_context()
            assert context.user_providers["shared"]["models"] == ["agent-model", "owner-model"]
            runtime = resolve_runtime_provider(requested="custom:shared", target_model="agent-model")
            assert runtime["api_key"] == f"synthetic-{owner.name}"
            assert _scoped_key_env("PRIVATE_LLM_KEY") == f"synthetic-{owner.name}"
            assert custom_provider_pool_key_candidates("https://example.invalid/v1", "custom:shared")[0] == "shared"
            assert path.read_bytes() == original
            assert not (profile / "auth.json").exists()
    assert configuration_at(profile)["model"] == {"default": "agent-model", "provider": "custom:shared"}


def test_a_model_choice_uses_the_existing_writer_and_never_copies_credentials(tmp_path):
    from hermes_cli.model_switch import ModelSwitchResult, persist_model_selection

    owner, a, b = [tmp_path / name for name in ("owner", "a", "b")]
    for home in (owner, a, b):
        home.mkdir()
    (owner / "config.yaml").write_text('model: {default: base, provider: openrouter}\n', encoding="utf-8")
    (a / "config.yaml").write_text('terminal: {backend: docker}\n', encoding="utf-8")
    with bound(a, owner):
        persist_model_selection(ModelSwitchResult(success=True, new_model="chosen",
            target_provider="openrouter", api_key="synthetic-do-not-copy"))
    chosen = configuration_at(a)["model"]
    assert (chosen.get("default"), chosen.get("provider")) == ("chosen", "openrouter")
    assert not configuration_at(b).get("model")
    assert configuration_at(owner)["model"] == {"default": "base", "provider": "openrouter"}
    saved = (a / "config.yaml").read_text(encoding="utf-8")
    assert "docker" in saved and "synthetic-do-not-copy" not in saved


def test_an_agent_profile_with_no_model_reaches_the_owners_custom_endpoint(tmp_path, monkeypatch):
    """A shipped agent's profile (``base``) names no model and follows the owner's; a ``custom`` sign-in's
    ``base_url`` lives in the owner's ``model:`` block. MUTATION: drop the owner's model from
    ``provider_configuration`` and this resolves "without credentials"; the control keeps its own model."""
    from hermes_cli.config import load_config
    from hermes_cli.runtime_provider import resolve_runtime_provider

    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    owner, base, own = (tmp_path / name for name in ("owner", "base", "own"))
    for home in (owner, base, own):
        home.mkdir()
    (owner / "config.yaml").write_text("model: {default: m, provider: custom, base_url: http://127.0.0.1:9/v1}\n",
                                       encoding="utf-8")
    (base / "config.yaml").write_text("agent_runtime: {redaction_mode: observe}\n", encoding="utf-8")
    (own / "config.yaml").write_text("model: {default: o, provider: openrouter}\n", encoding="utf-8")
    with bound(base, owner):
        assert resolve_runtime_provider(requested="custom", target_model="m")["base_url"] == "http://127.0.0.1:9/v1"
    with bound(own, owner):
        assert provider_configuration(load_config())["model"]["provider"] == "openrouter"


def test_one_look_for_a_model_reads_each_config_once(tmp_path, monkeypatch):
    """A turn's step "model and key" is one question; a key's address changed within it is still the new one."""
    from agent_runtime.runtime_config import loader
    from agent_runtime.serve.lifecycle import turn_steps
    from hermes_cli.runtime_provider import resolve_runtime_provider

    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    owner, agent = tmp_path / "owner", tmp_path / "agent"
    for home in (owner, agent):
        home.mkdir()
    (agent / "config.yaml").write_text("terminal: {backend: docker}\n", encoding="utf-8")

    def served_at(address):
        (owner / "config.yaml").write_text(f"model: {{default: m, provider: custom, base_url: {address}}}\n", encoding="utf-8")

    read, real = [], loader.configuration_at
    monkeypatch.setattr(loader, "configuration_at", lambda home: read.append(home) or real(home))
    monkeypatch.setattr("agent_runtime.runtime_config.configuration_at", loader.configuration_at)

    def asked():
        return resolve_runtime_provider(target_model="m")["base_url"]

    def twice():
        first = asked()
        served_at("http://127.0.0.1:11/v1")
        return first, asked()

    served_at("http://127.0.0.1:9/v1")
    with bound(agent, owner):
        asked()
        alone = len(read)
        read.clear()
        step = turn_steps._step("GatewayTurnPrepareMixin._resolve_session_agent_runtime", "model and key", twice)
        assert step() == ("http://127.0.0.1:9/v1", "http://127.0.0.1:11/v1")
    assert alone > 3 and sorted(home.name for home in read) == ["agent", "owner", "owner"]
