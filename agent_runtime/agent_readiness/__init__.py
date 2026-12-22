"""Says whether an agent can run on this machine.

The door of the fork feature ``agent-readiness``: upstream code and every other fork feature import only the names in
``__all__``; the modules here import one another, never this door. Its modules:

- ``profile_readiness``: whether a profile is ready to run: the readiness walk and its verdict row.
- ``profile_readiness_memo``: a persona's profile readiness, computed once per 15 s for every reader of a build.
- ``provider_readiness``: whether a persona's provider and runtime packages are ready here, the provider verdict
  memoised 60 s.
- ``readiness_words``: the readiness codes a readiness row carries and the issue that pairs one with its line.
- ``skill_readiness``: whether a persona's skills resolve here: the resolution rows, the missing ids and the hash halves.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "stores"

# name -> module owning it: the single source of truth for __all__ and __getattr__. A name equal to its module's last
# segment exports the module itself.
_LAZY_EXPORTS: dict[str, str] = {
    "cached_provider_readiness": "agent_runtime.agent_readiness.provider_readiness",
    "missing_skill_ids": "agent_runtime.agent_readiness.skill_readiness",
    "profile_readiness": "agent_runtime.agent_readiness.profile_readiness",
    "profile_readiness_for_persona": "agent_runtime.agent_readiness.profile_readiness",
    "profile_readiness_for_visibility": "agent_runtime.agent_readiness.profile_readiness_memo",
    "provider_issue": "agent_runtime.agent_readiness.provider_readiness",
    "READINESS_AUTH_ATTENTION": "agent_runtime.agent_readiness.readiness_words",
    "READINESS_MCP_ATTENTION": "agent_runtime.agent_readiness.readiness_words",
    "readiness_walk_scope": "agent_runtime.agent_readiness.profile_readiness",
    "resolve_skill_names": "agent_runtime.agent_readiness.skill_readiness",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)


def __dir__() -> list[str]:
    return __all__
