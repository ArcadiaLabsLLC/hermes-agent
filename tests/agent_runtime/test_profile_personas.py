"""Whose agent a profile's turn runs as: every agent that names the profile's folder, by whatever name leads there."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.timeout(15)


@pytest.fixture
def agents(tmp_path, monkeypatch):
    """``agents(name=profile, ...)`` keeps agents; answers ``owners(profile)``, the ids of those who own it."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.agents.identity.agent_records import profile_personas
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.profiles import create_profile, get_profile_dir

    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "store"))
    (tmp_path / "home").mkdir()
    for name in ("neko", "mika"):
        create_profile(name, no_alias=True, no_skills=True)

    def keep(**named):
        for name, profile in named.items():
            AgentStore().save(AgentPersona(id=name, display_name=name, role="agent", hermes_profile=profile))
        return lambda profile: sorted(p.id for p in profile_personas(get_profile_dir(profile)))

    return keep


def test_each_profile_is_its_own_agents_and_a_shared_one_is_everyones(agents):
    owners = agents(neko="neko", mika="mika", twin=" Neko ", plain=None, gone="nobody", base="default")
    assert (owners("neko"), owners("mika"), owners("default"), owners("nobody")) == (["neko", "twin"], ["mika"], ["base"], [])


def test_an_agent_whose_profile_is_a_link_to_anothers_shares_it(agents):
    from hermes_cli.profiles import get_profile_dir

    os.symlink(get_profile_dir("neko"), get_profile_dir("alias"), target_is_directory=True)
    owners = agents(neko="neko", mika="mika", alias="alias")
    assert owners("neko") == owners("alias") == ["alias", "neko"] and owners("mika") == ["mika"]
    os.unlink(get_profile_dir("alias"))  # seen at once: nothing is remembered
    assert owners("neko") == ["neko"]


def test_a_profile_name_that_is_none_is_refused_not_passed_over(agents):
    owners = agents(neko="neko", odd="  ")
    with pytest.raises(ValueError):
        owners("neko")
