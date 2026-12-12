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
        model=None,
        provider=None,
        api_mode="codex_responses",
        system_prompt_path="",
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
