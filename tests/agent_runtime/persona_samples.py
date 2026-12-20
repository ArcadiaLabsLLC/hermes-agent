from __future__ import annotations

from agent_runtime.vocabulary import AgentPersona
from agent_runtime.vocabulary import AutonomyLevel
from agent_runtime.vocabulary import PROFILE_ROLE_SENTINEL


SAMPLE_PROFILE_TOOLSETS = [
    "file",
    "search",
    "terminal",
    "code_execution",
    "session_search",
    "skills",
    "agent_chat",
    "board",
]


def sample_persona(
    persona_id: str = "dev",
    *,
    role: str | None = None,
    hermes_profile: str | None = None,
    skills: list[str] | None = None,
) -> AgentPersona:
    roles = {
        "neko_supervisor": "alice_supervisor",
        "dev": "dev",
        "backend_dev": "dev",
        "qa": "qa",
        "base": PROFILE_ROLE_SENTINEL,
    }
    return AgentPersona(
        id=persona_id,
        display_name=persona_id.replace("_", " ").title(),
        role=role or roles.get(persona_id, "custom-reviewer"),
        autonomy=AutonomyLevel.PROPOSE_ONLY.value,
        hermes_profile=hermes_profile,
        skills=list(skills or []),
    )


def sample_personas() -> list[AgentPersona]:
    neko = sample_persona(
        "neko_supervisor",
        skills=["local/harness-runtime-model"],
    )
    neko.display_name = "Neko Mission Lead"
    dev = sample_persona(
        "dev",
        hermes_profile="gpt-launcher",
        skills=["local/harness-runtime-model", "local/harness-dev-delivery", "local/harness-qa-verdict", "local/launcher-mcp-operations"],
    )
    dev.display_name = "Launcher Dev Agent"
    dev.repo_scope_label = "EterniaLauncher"
    backend = sample_persona(
        "backend_dev",
        hermes_profile="backend-dev",
        skills=["local/harness-runtime-model", "local/harness-dev-delivery"],
    )
    backend.display_name = "Backend Dev Agent"
    backend.repo_scope = "X:/Unreal Engine/Engine/EterniaBackend/eternia-backend"
    backend.repo_scope_label = "EterniaBackend"
    qa = sample_persona(
        "qa",
        hermes_profile="qa",
        skills=["local/harness-qa-verdict", "local/launcher-mcp-operations"],
    )
    qa.display_name = "QA Agent"
    return [neko, dev, backend, qa, sample_persona("base", hermes_profile="base")]


def save_discovered_profile_persona(name: str, *, make_profile: bool = False) -> AgentPersona:
    """Store the ``profile_<name>`` row profile discovery (``reconcile_profile_personas``) saves for a
    profile no persona owns: the one way an unowned profile becomes placeable. ``make_profile`` first
    creates the real profile discovery would have found (a placement needs it)."""
    from agent_runtime.agents import AgentStore

    if make_profile:
        from hermes_cli.profiles import create_profile

        create_profile(name, no_alias=True, no_skills=True)

    display = " ".join(word[:1].upper() + word[1:] for word in name.replace("-", "_").split("_") if word) or name
    persona = AgentPersona(
        id=f"profile_{name}", display_name=display, role=PROFILE_ROLE_SENTINEL,
        autonomy=AutonomyLevel.PROPOSE_ONLY.value, hermes_profile=name,
        include_profile_memory=True, readiness={"auto_discovered_profile": True},
    )
    AgentStore().save(persona)
    return persona


def hold_model(profile: str | None = None, *, model: str | None = None, provider: str | None = None,
               api_mode: str | None = None) -> None:
    """Give an agent a model where it is held (owner 2026-12-20): its profile's ``config.yaml`` ``model:``
    block, merged into what is there (``profile=None``: the active home's, the machine default). A named
    profile that does not exist yet is made first, so the agent's binding reads ready."""

    from hermes_constants import get_hermes_home
    from hermes_cli.profiles import create_profile, get_profile_dir, profile_exists

    from agent_runtime.vocabulary import yaml_io

    if profile and not profile_exists(profile):
        create_profile(profile)
    home = get_profile_dir(profile) if profile else get_hermes_home()
    home.mkdir(parents=True, exist_ok=True)
    path = home / "config.yaml"
    config = (yaml_io.load(path.read_text(encoding="utf-8")) if path.is_file() else None) or {}
    block = config.get("model") if isinstance(config.get("model"), dict) else {}
    block.update({key: value for key, value in (("default", model), ("provider", provider), ("api_mode", api_mode))
                  if value is not None})
    config["model"] = block
    path.write_text(yaml_io.dump(config), encoding="utf-8")
