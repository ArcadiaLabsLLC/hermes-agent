"""The models an agent's chat turns to when its first cannot answer: its profile's own list, else its install's.

Upstream reads that list in one place for a chat, background work, the review after a turn and a worker, and only from
the profile the turn runs in. An agent's profile rarely names one: the person's stands in the install's config, beside
the providers and the model an agent takes from there too. That model is the agent's own, never a fallback.
"""

from __future__ import annotations

import functools
import logging

__layer__ = "stores"
__all__ = ["fall_back_as_the_install", "keep_agents_on_the_installs_model"]

logger = logging.getLogger(__name__)


def fall_back_as_the_install() -> None:
    """Called by the eternia-harness plugin's registration, so every owner has it, a phone's too. Once a process."""
    from agent_runtime.upstream_doors import fallback_models_read
    from gateway import run_config_loaders

    read = fallback_models_read()
    if hasattr(read, "__wrapped__"):
        return

    @functools.wraps(read)
    def with_the_installs(runner) -> list | None:
        return read(runner) or _the_installs()

    setattr(run_config_loaders.GatewayConfigLoadersMixin, read.__name__, with_the_installs)


def keep_agents_on_the_installs_model() -> None:
    """Upstream drops an agent after a turn that ran on another model than its profile names, as a fallback did. One whose
    profile names none runs on the install's, so it was dropped after every turn: built again for the next one, its
    provider's cached prompt lost, and the helpers it left running without the agent that Stop looks for."""
    from agent_runtime.upstream_doors import fallback_baseline_model
    from gateway import run_agent_cache

    baseline = fallback_baseline_model()
    if hasattr(baseline, "__wrapped__"):
        return

    @functools.wraps(baseline)
    def with_the_turns(runner, session_key, source, agent, *, policy_model=None):
        # MUTATION: pass ``policy_model`` as it came and test_an_agent_on_the_installs_model_stays_after_its_turn finds it gone.
        return baseline(runner, session_key, source, agent, policy_model=policy_model or _the_turns(runner, source))

    setattr(run_agent_cache.GatewayAgentCacheMixin, baseline.__name__, with_the_turns)


def _the_turns(runner, source) -> str | None:
    """The model a turn of this chat runs on now, by the chat's own policy; None for a chat without one."""
    from gateway.session_authorities import active_authority
    from gateway.session_policy import policy_for_source, turn_model

    policy = policy_for_source(runner, source)
    return None if policy is None else turn_model(policy, active_authority(runner))


def _the_installs() -> list | None:
    """The install's list for the agent whose profile the turn runs in; None in any other profile. Never raises, as
    upstream's reader never does."""
    from agent_runtime.agents.identity.agent_records import agent_profile_config
    from hermes_cli.fallback_config import get_fallback_chain
    from hermes_constants import get_hermes_home

    try:
        return get_fallback_chain(agent_profile_config(get_hermes_home(), {})) or None
    except Exception:
        logger.warning("the install's fallback models could not be read; this turn has none", exc_info=True)
        return None
