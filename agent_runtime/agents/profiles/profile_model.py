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
- :func:`effective_model_payload`: the model cascade one chat turn folds (chat override > instance override >
  profile model > runtime default), with its reasoning effort and capabilities.
- :func:`reasoning_config_for`: the instance's effort when given, else the active profile's reasoning effort.
- :func:`reasoning_effort_label`: a reasoning config as the one word the wire carries.
- :func:`set_persona_profile_model`: the write, through the providers door's agent-profile model writer
  (``providers.set_agent_profile_model``) inside the persona's profile home; its refusals are
  :class:`ProfileModelRefused`.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from agent_runtime.agents.profiles.profile_context import persona_profile_context
from agent_runtime.install_roots import resolve_persona_profile

if TYPE_CHECKING:
    from agent_runtime.install_roots import PersonaProfileBinding
    from agent_runtime.vocabulary import ModelChoice

_logger = logging.getLogger(__name__)

__layer__ = "stores"

__all__ = [
    "ProfileModelRefused",
    "agent_model_choice",
    "effective_model_payload",
    "persisted_agent_models",
    "persona_profile_model",
    "persona_profile_tier",
    "reasoning_config_for",
    "reasoning_effort_label",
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


def effective_model_payload(
    *,
    persona,
    config,
    override: dict[str, object] | None,
    instance=None,
) -> dict[str, object]:
    """Effective-model cascade for one chat turn.

    Tiers (highest wins): chat-session override > instance override > the agent's
    profile ``config.yaml`` model (owner 2026-12-20: held once, by the profile) >
    agent_runtime config default. Reasoning effort cascades the same way: the chat's
    own effort > the instance's > the profile's. ``default_*`` stays the
    profile/config tier so the instance tier is reported honestly instead of
    being folded in silently; ``agent_*`` is what future turns/runs of THIS
    agent use when no chat override is active.
    """
    default_provider = getattr(config, "default_provider", None)
    default_model = getattr(config, "default_model", None)
    profile_api_mode = None
    # An instance whose persona left the roster still gets a summary; it has no
    # profile to scope into, so only the instance and config tiers apply.
    binding, profile_choice = persona_profile_tier(persona)
    chat_effort = (override or {}).get("reasoning_effort")
    effort = chat_effort or getattr(instance, "reasoning_effort", None)
    reasoning = None
    if binding is not None and binding.readiness == "ready":
        default_model = profile_choice.model or default_model
        default_provider = profile_choice.provider or default_provider
        profile_api_mode = profile_choice.api_mode
        with persona_profile_context(binding):
            effective_model = ((override or {}).get("model") or getattr(instance, "model", None)
                               or default_model)
            reasoning = reasoning_config_for(effort, effective_model)
    elif effort:
        from hermes_constants import parse_reasoning_effort
        reasoning = parse_reasoning_effort(effort)
    instance_provider = getattr(instance, "provider", None) if instance is not None else None
    instance_model = getattr(instance, "model", None) if instance is not None else None
    agent_provider = instance_provider or default_provider
    agent_model = instance_model or default_model
    provider = (override or {}).get("provider") or agent_provider
    model = (override or {}).get("model") or agent_model
    from agent_runtime.providers import turn_api_mode
    from agent_runtime.providers import ReasoningCapabilities, reasoning_capabilities

    # The agent tier's api_mode belongs to the agent tier's provider: a chat override onto
    # another provider derives its own (RT-CONV-MODEL-SELECT-STALE-API-MODE). The run
    # (``persona_runtime``), the prewarm and the runtime signature read this one answer.
    tier_api_mode = getattr(instance, "api_mode", None) or profile_api_mode
    effective_api_mode = turn_api_mode(agent_provider, tier_api_mode, provider, model)
    capabilities = ReasoningCapabilities(provider, model)
    if binding is not None and binding.readiness == "ready":
        with persona_profile_context(binding):
            from hermes_cli.config import load_config

            profile_config = load_config() or {}
            model_config = profile_config.get("model") or {}
            api_mode = turn_api_mode(agent_provider, getattr(instance, "api_mode", None) or (
                model_config.get("api_mode") if isinstance(model_config, dict) else None), provider, model)
            capabilities = reasoning_capabilities(
                provider, model, api_mode=api_mode,
                default_effort=reasoning_effort_label(reasoning_config_for(None, model)),
                config=profile_config,
                base_url=getattr(instance, "base_url", None) or (
                    model_config.get("base_url") if isinstance(model_config, dict) else None),
            )
    elif binding is None:
        capabilities = reasoning_capabilities(provider, model, api_mode=turn_api_mode(
            agent_provider, getattr(instance, "api_mode", None), provider, model))
    return {
        "default_provider": default_provider,
        "default_model": default_model,
        "instance_provider": instance_provider,
        "instance_model": instance_model,
        "agent_provider": agent_provider,
        "agent_model": agent_model,
        "chat_provider": (override or {}).get("provider"),
        "chat_model": (override or {}).get("model"),
        "effective_provider": provider,
        "effective_model": model,
        "effective_api_mode": effective_api_mode,
        "effective_reasoning_effort": reasoning_effort_label(reasoning),
        "chat_reasoning_effort": chat_effort,
        "reasoning_effort_source": ("conversation" if chat_effort else "instance" if effort
                                    else "profile" if reasoning else "default"),
        "reasoning_capabilities": capabilities.wire(),
        "model_is_default": not bool(override and ((override.get("provider") or "") or (override.get("model") or ""))),
        "model_is_instance_override": bool(instance_provider or instance_model),
        "scope": "mission_control_chat_session",
    }


def reasoning_config_for(effort: str | None, model: str | None) -> dict | None:
    """The instance's effort when given, else the ACTIVE profile's
    ``agent.reasoning_effort`` (per-model override first) — the chokepoint every
    upstream surface uses. Read inside the persona's profile scope, so
    ``load_config`` is that profile's. The resident actor's
    ``turn_reasoning_config`` and the effective-model payload both resolve here."""

    from hermes_constants import parse_reasoning_effort

    if effort:
        return parse_reasoning_effort(effort)
    try:
        from hermes_cli.config import load_config
        from hermes_constants import resolve_reasoning_config

        return resolve_reasoning_config(load_config() or {}, model or "")
    except Exception:
        _logger.debug("profile reasoning effort unreadable", exc_info=True)
        return None


def reasoning_effort_label(config) -> str | None:
    """``{"enabled": .., "effort": ..}`` as the one word the wire carries; None = no config."""

    if not isinstance(config, dict):
        return None
    if config.get("enabled") is False:
        return "none"
    return str(config.get("effort") or "") or None
