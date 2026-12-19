"""``hermes harness init`` gives every root the shipped agents it lacks, and nothing else ever.

Rows ``RT-FRESH-INSTALL-SEEDS-NEKO`` (owner 2026-11-18): a new install's default
agent is Neko; a second init is a no-op; ``RT-FU-AN-INSTALL-THAT-ALREADY-HAS-AGENTS-GETS-NEKO-MISSION-LEAD-TOO``
(owner 2026-12-04): a root that already has agents gets her too, unless its ``neko`` profile is its own; the shipped SOUL says nothing about the owner. ``RT-BUNDLED-AGENTS-LIVE-IN-THE-BUILD``
(owner 2026-11-19): Base Agent ships beside her, and both are references to the build.
"""

from __future__ import annotations

import argparse
import json

from agent_runtime.agents import fresh_install_seed
from agent_runtime.store import load_agent_runtime_config
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.agents import AgentStore
from hermes_cli.harness_parts.parser import build_parser
from hermes_cli.profiles import get_profile_dir


def _init(capsys) -> dict:
    parser = argparse.ArgumentParser()
    build_parser(parser.add_subparsers(dest="command"))
    args = parser.parse_args(["harness", "init", "--json"])
    capsys.readouterr()
    assert args.func(args) == 0
    return json.loads(capsys.readouterr().out)


def _tree(root):
    return sorted(
        (str(p.relative_to(root)), p.read_bytes() if p.is_file() else b"")
        for p in root.rglob("*")
    )


def test_a_fresh_root_gets_neko_mission_lead_with_her_profile_and_soul(capsys):
    data = _init(capsys)

    assert data["personas"] == ["base", "neko_supervisor"]
    neko = AgentStore().get("neko_supervisor")
    assert neko.display_name == "Neko Mission Lead"
    assert neko.hermes_profile == "neko"
    assert (neko.model, neko.provider, neko.api_mode) == (None, None, None)
    assert neko.skills == ["local/harness-runtime-model"]  # a pointer to where the skill lives (b6b7506a97)
    assert neko.role == "alice_supervisor"
    home = get_profile_dir("neko")
    shipped = fresh_install_seed._SOUL_SOURCE.read_text(encoding="utf-8")
    assert (home / "SOUL.md").read_text(encoding="utf-8") == shipped
    assert (home / "config.yaml").is_file()


def test_a_second_init_changes_nothing(capsys):
    first = _init(capsys)
    home = get_profile_dir("neko")
    record = AgentStore().get("neko_supervisor")
    before = _tree(home)

    assert _init(capsys) == first
    assert _tree(home) == before
    assert AgentStore().get("neko_supervisor") == record
    # Not merely the same bytes: the seed declines outright once a persona exists.
    assert fresh_install_seed.seed_fresh_install_persona(load_agent_runtime_config()) == []


def _discovered_neko() -> AgentPersona:
    """Profile discovery's unedited record over the ``neko`` profile (``reconcile_profile_personas``)."""
    from agent_runtime.vocabulary import AutonomyLevel
    from agent_runtime.vocabulary import PROFILE_ROLE_SENTINEL

    return AgentStore().save(AgentPersona(
        id="profile_neko", display_name="Neko", role=PROFILE_ROLE_SENTINEL, model=None, provider=None,
        api_mode=None, autonomy=AutonomyLevel.PROPOSE_ONLY.value, hermes_profile="neko",
        include_profile_memory=True, readiness={"auto_discovered_profile": True},
    ))


def test_a_root_that_already_has_agents_gets_neko_and_base_beside_them(capsys):
    """RT-FU-AN-INSTALL-THAT-ALREADY-HAS-AGENTS-GETS-NEKO-MISSION-LEAD-TOO: an install made before Neko
    shipped gets her at its next init, as a fresh one does; its own agent is untouched."""
    someone = AgentStore().save(AgentPersona("someone", "Someone", "agent", None, None, None))

    data = _init(capsys)

    assert data["personas"] == ["base", "neko_supervisor", "someone"]
    assert AgentStore().get("someone") == someone
    shipped = fresh_install_seed._SOUL_SOURCE.read_text(encoding="utf-8")
    assert (get_profile_dir("neko") / "SOUL.md").read_text(encoding="utf-8") == shipped
    assert AgentStore().get("neko_supervisor").display_name == "Neko Mission Lead"
    home, record, before = get_profile_dir("neko"), AgentStore().get("neko_supervisor"), _tree(get_profile_dir("neko"))
    assert _init(capsys) == data
    assert (_tree(home), AgentStore().get("neko_supervisor")) == (before, record)
    assert fresh_install_seed.seed_fresh_install_persona(load_agent_runtime_config()) == []


def test_a_users_own_neko_profile_on_a_root_with_agents_keeps_neko_out(capsys):
    AgentStore().save(AgentPersona("someone", "Someone", "agent", None, None, None))
    home = get_profile_dir("neko")
    home.mkdir(parents=True)
    (home / "SOUL.md").write_text("the user's own neko", encoding="utf-8")
    discovered = _discovered_neko()
    before = _tree(home)

    data = _init(capsys)

    assert "neko_supervisor" not in data["personas"]
    assert AgentStore().get("profile_neko") == discovered
    assert _tree(home) == before


def test_a_discovery_over_the_seeds_own_profile_folds_into_neko(capsys):
    """A run interrupted between staging Neko's profile and saving her leaves the seed's marker; discovery's
    record over that profile is folded into Neko (place_shipped), not listed beside her."""
    AgentStore().save(AgentPersona("someone", "Someone", "agent", None, None, None))
    fresh_install_seed._stage_neko_profile(get_profile_dir("neko"))
    _discovered_neko()

    data = _init(capsys)

    assert "neko_supervisor" in data["personas"]
    assert "profile_neko" not in data["personas"]


def test_a_neko_profile_the_seed_did_not_stage_is_never_overwritten(capsys):
    home = get_profile_dir("neko")
    home.mkdir(parents=True)
    (home / "SOUL.md").write_text("the user's own neko", encoding="utf-8")

    data = _init(capsys)

    assert data["personas"] == ["base"]
    assert (home / "SOUL.md").read_text(encoding="utf-8") == "the user's own neko"


def test_the_shipped_soul_says_nothing_about_the_owner():
    soul = fresh_install_seed._SOUL_SOURCE.read_text(encoding="utf-8")

    assert soul.strip()
    assert "tony" not in soul.lower()
