"""The models an agent's chat turns to when its first cannot answer: its profile's own list, else its install's.

Upstream reads that list in one place for a chat, background work, the review after a turn and a worker, and only from
the profile the turn runs in. An agent's profile rarely names one: the person's stands in the install's config, beside
the providers and the model an agent takes from there too.
"""

from __future__ import annotations

import functools
import logging

__layer__ = "stores"
__all__ = ["fall_back_as_the_install"]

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
