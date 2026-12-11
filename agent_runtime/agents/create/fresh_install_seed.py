"""The shipped agents every harness root gets at init: Neko Mission Lead and Base Agent.

Owner rulings: "new installs default agent should be neko mission lead"
(2026-11-18, ``RT-FRESH-INSTALL-SEEDS-NEKO``); only Base Agent and Neko Mission
Lead ship, and they always update (2026-11-19, ``RT-BUNDLED-AGENTS-LIVE-IN-THE-BUILD``).
Personas otherwise stay data; this seed is narrow on purpose:

* it places each shipped agent the roster (persisted store merged over config
  records) lacks, on every root, so an install made before Neko shipped gains her
  at its next init (owner 2026-12-04, ``RT-FU-AN-INSTALL-THAT-ALREADY-HAS-AGENTS-GETS-NEKO-MISSION-LEAD-TOO``);
  nothing else is added and nothing present is rewritten;
* it writes REFERENCES (``origin: "eternia"``): the definition and Neko's SOUL are
  read from the build on every load (``agent_runtime.agents.create.bundled_agents``), so a later
  build updates them with no store write;
* it never overwrites: a ``neko`` profile this seed did not stage keeps Neko out (and
  its discovered ``profile_neko`` is not folded); placing goes through
  ``bundled_agents.sort_existing.place_shipped`` only once that guard passed;
* it ships no model and no provider — the user's own sign-in decides those;
* The persona seed uses the ``base`` profile provisioned by ``harness init``.

Eternia's console selects ``neko_supervisor`` first whenever it exists. Caller:
``hermes harness init`` (``hermes_cli/harness_parts/init_commands.py::_cmd_init``),
before the default scope is reconciled so both join it.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from hermes_cli.profiles import get_profile_dir
from hermes_cli.profiles_initialization import finish_profile_layout

from agent_runtime.vocabulary import yaml_io
from agent_runtime.agents.create.bundled_agents import shipped_agent
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.store import AgentRuntimeConfig
from agent_runtime.store import agent_create_lock
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.agents.create.persona_seed_defaults import persona_profile_homes, seed_persona_profile
from agent_runtime.agents.identity.agent_store import AgentStore

__layer__ = "stores"
__all__ = ["BASE_PERSONA_ID", "NEKO_PERSONA_ID", "NEKO_PROFILE", "seed_fresh_install_persona", "stage_shipped_profile"]

BASE_PERSONA_ID = "base"
NEKO_PERSONA_ID = "neko_supervisor"
NEKO_PROFILE = "neko"
_SOUL_SOURCE = Path(__file__).resolve().parent / "seed_souls" / "neko.md"
#: Written into the profile this seed stages, so a run interrupted between the
#: profile publish and the record save finishes on the next init instead of
#: refusing a profile it cannot tell from a user's own.
_SEED_MARKER = ".eternia-seeded-persona"


def _stage_neko_profile(home: Path) -> None:
    stage_shipped_profile(home, _SOUL_SOURCE.read_text(encoding="utf-8"), NEKO_PERSONA_ID)


def stage_shipped_profile(home: Path, soul: str, persona_id: str) -> None:
    """Publish a shipped agent's profile atomically: built in a sibling temp dir, then renamed."""

    home.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home.parent, prefix=f".{home.name}-") as temp:
        stage = Path(temp) / "profile"
        stage.mkdir()
        (stage / "config.yaml").write_text(yaml_io.dump({}), encoding="utf-8")
        finish_profile_layout(
            stage, no_skills=False, clone_all=False, description=None,
            soul=soul,
        )
        (stage / _SEED_MARKER).write_text(persona_id, encoding="utf-8")
        os.rename(stage, home)


def _seeded_by_us(home: Path) -> bool:
    marker = home / _SEED_MARKER
    return (
        not home.is_symlink() and not marker.is_symlink() and marker.is_file()
        and marker.read_text(encoding="utf-8") == NEKO_PERSONA_ID
    )


def seed_fresh_install_persona(cfg: AgentRuntimeConfig) -> list[AgentPersona]:
    """Place each shipped agent this root lacks; ``[]`` when it lacked none (or Neko's profile is the user's own)."""

    if _missing_shipped(cfg) == []:
        return []
    with agent_create_lock(f"fresh-install-{NEKO_PERSONA_ID}"):
        missing = _missing_shipped(cfg)
        store = AgentStore()
        seeded: list[AgentPersona] = []
        if NEKO_PERSONA_ID in missing and _neko_profile_is_ours():
            neko = _place(NEKO_PERSONA_ID, store)
            seeded.append(neko)
            # The owner-ruled config seed keys every persona create fills (2026-10-03),
            # through their one writer, as ``persona_profiles.promote_profile_to_persona`` does.
            for profile_home in persona_profile_homes([neko]):
                seed_persona_profile(profile_home)
        if BASE_PERSONA_ID in missing:
            seeded.append(_place(BASE_PERSONA_ID, store))
    return seeded


def _missing_shipped(cfg: AgentRuntimeConfig) -> list[str]:
    present = {persona.id for persona in ensure_persisted_personas(cfg)}
    return [persona_id for persona_id in (NEKO_PERSONA_ID, BASE_PERSONA_ID) if persona_id not in present]


def _neko_profile_is_ours() -> bool:
    """Stage Neko's profile when it is absent; a ``neko`` profile the seed did not stage keeps Neko out."""

    home = get_profile_dir(NEKO_PROFILE)
    if home.exists() or home.is_symlink():
        return _seeded_by_us(home)
    _stage_neko_profile(home)
    return True


def _place(persona_id: str, store: AgentStore) -> AgentPersona:
    """The shipped reference, through the one door that places it (an unedited discovery over its profile folds in)."""

    from agent_runtime.agents.create.bundled_agents.sort_existing import place_shipped

    place_shipped(shipped_agent(persona_id), store)
    return store.get(persona_id)
