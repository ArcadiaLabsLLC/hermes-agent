"""The agent records as this install reads them: one, all, and those whose own profile a home is.

A record that references a shipped agent reads with the build's definition (``agents.shipped_records``): the one read
every roster consumer goes through. ``agent_store.py`` writes them.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from agent_runtime.agents.locations import agent_path, agents_dir
from agent_runtime.agents.shipped_records import resolve_record
from agent_runtime.store import _list_models, _read_model
from agent_runtime.vocabulary import AgentPersona, NotFound, read_once

__layer__ = "stores"

__all__ = ["agent_home", "agent_profile_config", "profile_personas", "read_agent", "read_agents"]

logger = logging.getLogger(__name__)


def read_agent(persona_id: str) -> AgentPersona:
    return resolve_record(_read_model(AgentPersona, agent_path(persona_id)))


def read_agents() -> list[AgentPersona]:
    folder = agents_dir()
    return list(read_once(("agents", folder), lambda: [resolve_record(row) for row in _list_models(AgentPersona, folder)]))


def agent_home(persona_id: str) -> Path | None:
    """The home of the agent's own profile, where its turns run and its skills load; None for an unknown agent or one
    with no profile of its own."""

    from agent_runtime.install_roots import resolve_persona_profile

    try:
        return resolve_persona_profile(read_agent(persona_id)).profile_home
    except NotFound:
        return None


def profile_personas(home: Path) -> list[AgentPersona]:
    """The agent records whose own profile is the one at ``home``."""

    from agent_runtime.install_roots import resolve_persona_profile
    from hermes_cli.profiles import get_profile_dir

    here, profiles = home.resolve(), get_profile_dir("named").parent
    return [persona for persona in read_agents()
            if persona.hermes_profile and _may_lie_at(here, profiles, persona.hermes_profile)
            and (own := resolve_persona_profile(persona).profile_home) and own.resolve() == here]


def _may_lie_at(here: Path, profiles: Path, profile: str) -> bool:
    """False for a profile whose folder plainly is another than ``here``: named otherwise, and no link. A chat's owner
    asks this of every agent some twenty times a message; the full look at a folder is some ninety questions to the disk."""

    from hermes_cli.profiles import normalize_profile_name

    name = normalize_profile_name(profile)
    own = profiles / name
    return (name == "default" or os.path.normcase(name) == os.path.normcase(here.name)
            # MUTATION: leave the links out and test_an_agent_whose_profile_is_a_link_to_anothers_shares_it reddens.
            or own.is_symlink() or own.is_junction())


def agent_profile_config(home: Path | str, live: dict) -> dict:
    """``live``, the current config of the profile at ``home``, as a chat on the session authority resolves from it: an
    agent's profile takes the model and the provider entries it does not name from its install's, whoever started the
    owner. A profile no agent record names, or whose records do not read, stays as it is."""

    from agent_runtime.providers import filled_from_the_install, shared_homes
    from hermes_constants import get_default_hermes_root

    install = Path(get_default_hermes_root(home=home))
    try:
        # MUTATION: drop the owner check and test_a_plain_profile_takes_nothing_from_the_install reddens.
        if install.resolve() == Path(home).resolve() or not profile_personas(Path(home)):
            return live
    except Exception:
        logger.warning("agent records unreadable: the profile at %s runs on its own config", home, exc_info=True)
        return live
    return filled_from_the_install(install, shared_homes(Path(home)), live)
