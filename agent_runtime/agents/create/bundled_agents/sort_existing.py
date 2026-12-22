"""Stage a shipped agent's profile and place its reference (the fresh-install seed and a realm pull).

Row ``RT-BUNDLED-AGENTS-EXISTING-RECORDS-SORTED`` (owner 2026-11-19).
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from hermes_cli.profiles_initialization import finish_profile_layout

from agent_runtime.vocabulary import yaml_io
from agent_runtime.agents.catalog import ShippedAgent, shipped_agent
from agent_runtime.agents.create.bundled_agents.resolve import reference_record

__layer__ = "stores"

__all__ = ["SEED_MARKER", "place_if_missing", "place_shipped", "stage_shipped_profile"]


#: Written into the profile a shipped agent's staging publishes, so a run interrupted between the
#: profile publish and the record save finishes on the next init instead of
#: refusing a profile it cannot tell from a user's own.
SEED_MARKER = ".eternia-seeded-persona"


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
        (stage / SEED_MARKER).write_text(persona_id, encoding="utf-8")
        os.rename(stage, home)


def place_shipped(shipped: ShippedAgent, store) -> None:
    """Add the shipped reference (staging its profile when none exists)."""

    from hermes_cli.profiles import get_profile_dir

    soul = shipped.soul_text()
    home = get_profile_dir(shipped.definition["hermes_profile"])
    if soul is not None and not (home.exists() or home.is_symlink()):
        stage_shipped_profile(home, soul, shipped.id)
    store.save(reference_record(shipped))


def place_if_missing(persona_id: str, *, dry_run: bool) -> bool:
    """Add the shipped reference when this install has no agent under ``persona_id``.

    A realm's seats may sit at a shipped agent the member's install never held
    (an install whose own ``neko`` profile keeps Neko out at init). Returns whether one was (or, dry,
    would be) added.
    """

    from agent_runtime.agents.identity.roster import ensure_persisted_personas
    from agent_runtime.agents.identity.agent_store import AgentStore

    shipped = shipped_agent(persona_id)
    if shipped is None or any(persona.id == persona_id for persona in ensure_persisted_personas()):
        return False
    if not dry_run:
        place_shipped(shipped, AgentStore())
    return True
