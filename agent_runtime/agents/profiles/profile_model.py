"""An agent's model, held once by its Hermes profile: ``<profile home>/config.yaml`` ``model.{default, provider, api_mode}``.

Owner ruling 2026-12-20: the persona record keeps who the agent is and its skill pointers; its model is its
profile's, the block every turn of it already reads. An instance override and a chat override stay overrides
above it, and the runtime default below it. The model is not realm-shared (it depends on each machine's
provider logins): a shared agent runs on the member machine's default until it is picked there.

- :func:`persona_profile_model`: the model the persona's profile names (a persona bound to no profile reads
  the active home's, the machine default it runs on).
- :func:`persona_profile_tier`: the profile tier a chat's model cascade folds: the persona's profile binding
  and the model that profile names, resolved once.
- :func:`persisted_agent_models`: the model every persisted agent's profile names (the roster the runtime
  health block checks).
- :func:`agent_model_choice`: what a turn of the agent with no chat override runs on: the instance override,
  else its profile's model, else the runtime default.
- :func:`set_persona_profile_model`: the write, through the providers door's agent-profile model writer
  (``providers.set_agent_profile_model``) inside the persona's profile home; its refusals are
  :class:`ProfileModelRefused`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from agent_runtime.agents.profiles.profile_context import persona_profile_context
from agent_runtime.install_roots import resolve_persona_profile

if TYPE_CHECKING:
    from agent_runtime.install_roots import PersonaProfileBinding
    from agent_runtime.vocabulary import ModelChoice

__layer__ = "stores"

__all__ = [
    "ProfileModelRefused",
    "agent_model_choice",
    "persisted_agent_models",
    "persona_profile_model",
    "persona_profile_tier",
    "set_persona_profile_model",
]


class ProfileModelRefused(ValueError):
    """The persona's model write was refused: ``reason`` is ``profile_not_ready`` (no ready profile to hold it)
    or the providers writer's closed refusal reason, with its ``data``."""

    def __init__(self, reason: str, message: str, data: dict | None = None):
        super().__init__(message)
        self.reason = reason
        self.data = dict(data or {})


def _text(value: Any) -> str | None:
    text = str(value or "").strip() if isinstance(value, str) else ""
    return text or None


def persona_profile_model(persona) -> ModelChoice:
    """The ``model:`` block of ``persona``'s profile ``config.yaml`` (an ``agent_runtime.default_*`` pin there
    included, as the turn reads it); an empty choice when the profile is missing."""

    return _binding_model(resolve_persona_profile(persona))


def persona_profile_tier(persona) -> tuple[PersonaProfileBinding | None, ModelChoice]:
    """The profile tier of ``persona``'s model cascade: its profile binding (``None`` for no persona) and the
    model that profile names (an empty choice unless the binding is ready), the binding resolved once."""

    if persona is None:
        from agent_runtime.vocabulary import ModelChoice

        return None, ModelChoice()
    binding = resolve_persona_profile(persona)
    return binding, _binding_model(binding)


def persisted_agent_models(config=None) -> list[ModelChoice]:
    """The model every persisted agent's profile names, over ``config``'s roster (the serve profile's when
    omitted)."""

    from agent_runtime.agents.identity.roster import ensure_persisted_personas

    return [persona_profile_model(persona) for persona in ensure_persisted_personas(config)]


def _binding_model(binding: PersonaProfileBinding) -> ModelChoice:
    from agent_runtime.vocabulary import ModelChoice

    if binding.readiness != "ready":
        return ModelChoice()
    from hermes_constants import get_config_path

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.vocabulary import cached_yaml_file

    with persona_profile_context(binding):
        cfg = load_agent_runtime_config()
        raw = cached_yaml_file(get_config_path(), default=None)
    block = raw.get("model") if isinstance(raw, dict) else None
    api_mode = _text(block.get("api_mode")) if isinstance(block, dict) else None
    return ModelChoice(provider=cfg.default_provider, model=cfg.default_model, api_mode=api_mode)


def agent_model_choice(persona, instance=None, config=None) -> ModelChoice:
    """The model a turn of ``persona`` (through ``instance``) runs on with no chat override: the instance's
    override, else the profile's model, else ``config``'s runtime default (the serve profile's when omitted)."""

    from agent_runtime.vocabulary import ModelChoice

    profile = persona_profile_model(persona) if persona is not None else ModelChoice()
    if config is None:
        from agent_runtime.runtime_config import load_agent_runtime_config

        config = load_agent_runtime_config()
    provider = getattr(instance, "provider", None) or profile.provider or getattr(config, "default_provider", None)
    model = getattr(instance, "model", None) or profile.model or getattr(config, "default_model", None)
    api_mode = getattr(instance, "api_mode", None) or profile.api_mode
    return ModelChoice(provider=provider, model=model, api_mode=api_mode)


def set_persona_profile_model(
    persona, *, provider: str | None, model: str | None, use_default: bool, issued_at=None,
) -> dict:
    """Write ``persona``'s model into its profile's ``config.yaml``; refused ``profile_not_ready`` when it binds
    no profile or the profile is missing (writing the serve profile would move every agent's default).

    The providers door decides, writes and keeps the stale-write clock beside the model; a refusal it answers
    is raised here as :class:`ProfileModelRefused` with the writer's reason and data. A write that moved the block gives the ``persona.updated`` cue an
    agent record write gives, so every reader of the agent refreshes."""

    binding = resolve_persona_profile(persona)
    if not getattr(persona, "hermes_profile", None) or binding.readiness != "ready":
        raise ProfileModelRefused(
            "profile_not_ready",
            f"this agent's Hermes profile is not ready to hold its model: {binding.summary}",
        )
    from agent_runtime.providers import set_agent_profile_model

    with persona_profile_context(binding):
        result = set_agent_profile_model(provider=provider, model=model, use_default=use_default, issued_at=issued_at)
    if not result["ok"]:
        reason = result["reason"]
        raise ProfileModelRefused(reason, result["message"] or f"model write refused: {reason}", result["data"])
    if result["changed"]:
        from agent_runtime.store import EventLog, emit_store_event

        emit_store_event(EventLog(), "persona.updated",
                         {"persona_id": persona.id, "display_name": persona.display_name}, domain="store")
    return {**result, "profile": binding.hermes_profile}
