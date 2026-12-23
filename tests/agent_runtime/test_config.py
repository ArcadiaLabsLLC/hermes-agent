import pytest

from agent_runtime.runtime_config import load_agent_runtime_config, persona_records_from_config


def test_an_agents_own_settings_are_read_from_the_config(tmp_path):
    """Whose profile it runs on, what it may spend, and whether private memory and context files reach it."""
    p = tmp_path / "config.yaml"
    p.write_text(
        "agent_runtime:\n"
        "  personas:\n"
        "    dev:\n"
        "      hermes_profile: launcher-dev\n"
        "      required_mcp_servers: [launcher_qa]\n"
        "      repo_scope: /srv/project\n"
        "      include_profile_memory: true\n"
        "      include_core_context_files: true\n"
        "      max_total_tokens: 250000\n"
        "      max_api_calls: 6\n"
        "      max_wall_seconds: 180\n"
        "      iteration_budget: 7\n",
        encoding="utf-8",
    )

    dev = next(agent for agent in persona_records_from_config(load_agent_runtime_config(p)) if agent.id == "dev")

    assert (dev.hermes_profile, dev.required_mcp_servers, dev.repo_scope) == ("launcher-dev", ["launcher_qa"], "/srv/project")
    assert (dev.include_profile_memory, dev.include_core_context_files) == (True, True)
    assert (dev.max_total_tokens, dev.max_api_calls, dev.max_wall_seconds, dev.iteration_budget) == (250000, 6, 180, 7)

def test_neko_supervisor_does_not_inherit_head_agent_profile(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "agent_runtime:\n"
        "  head_agent_profile: captain\n"
        "  personas:\n"
        "    neko_supervisor:\n"
        "      display_name: Neko\n",
        encoding="utf-8",
    )

    personas = {persona.id: persona for persona in persona_records_from_config(load_agent_runtime_config(p))}

    assert personas["neko_supervisor"].hermes_profile is None


def test_neko_supervisor_profile_data_does_not_fall_back_to_head_agent(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "agent_runtime:\n"
        "  head_agent_profile: alice-mac\n"
        "  personas:\n"
        "    neko_supervisor:\n"
        "      hermes_profile: alice\n",
        encoding="utf-8",
    )

    personas = {persona.id: persona for persona in persona_records_from_config(load_agent_runtime_config(p))}

    assert personas["neko_supervisor"].hermes_profile == "alice"


# ---------------------------------------------------------------------------
# Single runtime-default authority (top-level model.default vs agent_runtime.*)
# ---------------------------------------------------------------------------


def test_runtime_default_override_wins_with_provenance(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "model:\n"
        "  default: gpt-5.6-luna\n"
        "  provider: openai-codex\n"
        "agent_runtime:\n"
        "  default_model: gpt-5.5\n",
        encoding="utf-8",
    )

    cfg = load_agent_runtime_config(p)

    # An explicit agent_runtime override still wins (backward compatible), but is
    # now provenance-stamped so surfaces can flag it as a shadow.
    assert cfg.default_model == "gpt-5.5"
    assert cfg.default_model_source == "agent_runtime.default_model"
    # Provider falls through to the top-level authority independently of model.
    assert cfg.default_provider == "openai-codex"
    assert cfg.default_provider_source == "model.provider"


def test_runtime_default_accepts_plain_string_model_block(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("model: gpt-x\n", encoding="utf-8")

    cfg = load_agent_runtime_config(p)

    assert cfg.default_model == "gpt-x"
    assert cfg.default_model_source == "model.default"


def test_runtime_default_empty_override_treated_as_unset(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text(
        "model:\n"
        "  default: gpt-5.6-luna\n"
        "agent_runtime:\n"
        "  default_model: '   '\n",
        encoding="utf-8",
    )

    cfg = load_agent_runtime_config(p)

    assert cfg.default_model == "gpt-5.6-luna"
    assert cfg.default_model_source == "model.default"


# ── positive controls for the config package's routing tables (sheet config.md §6) ──

_EVERY_SECTION_NON_DEFAULT = (
    "agent_runtime:\n"
    "  event_log:\n    rotation_cap_bytes: 1024\n"
    "  coordinator_permissions:\n    max_spawns: 2\n"
    "  mission_chat:\n    default_max_seconds: 600\n"
    "  mcp_admission:\n    enabled: true\n"
    "  terminal_envelope:\n    grants:\n      dev:\n        chat: [git]\n"
    "  tool_permissions:\n    default_mode: profile_default\n"
)


def _section_fields() -> dict[str, type]:
    """Every ``RuntimeConfig`` field whose default is itself a dataclass — a section."""

    import dataclasses

    from agent_runtime.runtime_config import RuntimeConfig

    sections = {}
    for f in dataclasses.fields(RuntimeConfig):
        if f.default_factory is not dataclasses.MISSING and dataclasses.is_dataclass(f.default_factory):
            sections[f.name] = f.default_factory
    return sections


def test_every_config_section_reaches_its_parser(tmp_path):
    """A YAML naming every section with a non-default value loads non-default in
    every section — a section the loader forgot would silently keep its dataclass
    default, which no other test can see."""

    p = tmp_path / "config.yaml"
    p.write_text(_EVERY_SECTION_NON_DEFAULT, encoding="utf-8")
    cfg = load_agent_runtime_config(p)
    sections = _section_fields()
    assert len(sections) >= 6, sections
    assert [name for name, cls in sections.items() if getattr(cfg, name) == cls()] == []


_KNOB_CASES = (
    ("mission_chat_compaction_threshold_tokens", "compaction_threshold_tokens: 40000", 40_000),
    ("mission_chat_clarify_token_binding", "clarify_token_binding: false", False),
    ("mission_chat_dispatch_session_policy", "dispatch_session_policy: sticky", "sticky"),
    ("mission_chat_default_max_seconds", "default_max_seconds: 600", 600.0),
    ("mission_chat_dispatch_max_seconds", "dispatch_max_seconds: 900", 900.0),
)


@pytest.mark.parametrize("reader,line,expected", _KNOB_CASES)
def test_a_knob_degrades_to_the_built_in_default_on_a_root_fault(monkeypatch, tmp_path, reader, line, expected):
    """The fault arm, with its positive control: the same ROOT config yields the
    configured value until the root load faults, then the built-in default."""

    from agent_runtime.runtime_config import knobs as config
    from agent_runtime.runtime_config import knobs, loader
    from agent_runtime.runtime_config.runtime_config import MissionChatConfig

    root = tmp_path / "config.yaml"
    root.write_text(f"agent_runtime:\n  mission_chat:\n    {line}\n", encoding="utf-8")
    monkeypatch.setattr(loader, "harness_root_config_path", lambda: root)
    assert getattr(config, reader)() == expected

    def _boom():
        raise RuntimeError("root config unreadable")

    monkeypatch.setattr(knobs, "load_root_runtime_config", _boom)
    assert getattr(config, reader)() == getattr(MissionChatConfig(), line.split(":", 1)[0])
