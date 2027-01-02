"""An agent placed nowhere still tells Eternia it ships with Eternia, or what it is based on.

RT-FU-AN-AGENT-PLACED-NOWHERE-TELLS-ETERNIA-IT-SHIPS-WITH-ETERNIA-OR-WHAT-IT-IS-BASED-ON (review w1122b.1).
``runtime.agent.directory`` lists placed instances only, so the persona row (``agent_views/template_rows.py::
_agent_summary``, the one builder of the snapshot's agents section and the persona state patch) is the only
row an agent with no instance reaches Eternia on. It now spreads ``directory_fields(agent)``, the one owner of
``origin`` / ``based_on`` / ``agent_name`` / ``locally_changed``, so no second list is kept.
"""

from __future__ import annotations

from dataclasses import replace

from agent_runtime.agents import catalog
from agent_runtime.agents import reference_record
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.agent_views import _agent_summary

NEKO = "neko_supervisor"


def test_a_shipped_agent_placed_nowhere_carries_its_eternia_mark():
    """KILLING MUTATION (run 2026-11-22): the ``**directory_fields(agent)`` line dropped from ``_agent_summary``
    -> KeyError 'origin' (red); restored -> green."""

    row = _agent_summary(reference_record(catalog.shipped_agent(NEKO)))

    assert row["origin"] == "eternia"
    assert row["locally_changed"] is False
    assert "based_on" not in row


def test_a_named_copy_placed_nowhere_carries_what_it_is_based_on():
    """KILLING MUTATION (run 2026-11-22): the same line dropped -> KeyError 'based_on' (red); restored -> green."""

    copy = replace(
        reference_record(catalog.shipped_agent(NEKO)),
        id="my_neko", display_name="My Neko", origin=None, based_on={"id": NEKO, "name": "Neko"},
    )

    row = _agent_summary(copy)

    assert row["based_on"] == {"id": NEKO, "name": "Neko"}
    assert row["agent_name"] == "My Neko"
    assert "origin" not in row


def test_an_agent_of_the_users_own_carries_neither_mark():
    row = _agent_summary(AgentPersona("mine", "Mine", "helper"))

    assert "origin" not in row and "based_on" not in row


def test_a_persona_list_row_says_where_the_profile_came_from(monkeypatch, isolate_agent_runtime_root):
    """``runtime.persona.list`` rows carry ``origin`` / ``locally_changed`` / ``based_on`` as ``persona.get`` does
    (RT-PKG-THE-AGENT-PROFILE-LIST-SAYS-WHERE-EACH-PROFILE-CAME-FROM, owner 2026-12-18 "yes add those fields"), and
    nothing else of the directory's (``agent_name`` stays the get's). KILLING MUTATION: drop the ``_origin`` spread in
    ``listing.read_persona_list`` -> no ``origin`` on the shipped row, red."""
    from agent_runtime.agent_views import template_listing as listing, template_rows as rows

    shipped = reference_record(catalog.shipped_agent(NEKO))
    copy = replace(shipped, id="my_neko", display_name="My Neko", origin=None, based_on={"id": NEKO, "name": "Neko"})
    mine = AgentPersona("mine", "Mine", "helper")
    agents = {agent.id: agent for agent in (shipped, copy, mine)}
    monkeypatch.setattr(listing, "runtime_personas_by_id", lambda: agents)
    monkeypatch.setattr(listing, "persona_readiness", lambda agents, **_: (
        None, {agent.id: {"readiness": "not_checked"} for agent in agents}))
    monkeypatch.setattr(listing, "_gateway_running", lambda profile, observed: False)
    monkeypatch.setattr(rows, "available_persona_summary", lambda agents: [])

    listed = {row["persona_id"]: row for row in listing.read_persona_list(skill_resolver=None)["agents"]}

    assert (listed[NEKO]["origin"], listed[NEKO]["locally_changed"]) == ("eternia", False)
    assert listed[NEKO]["hermes_profile"] == shipped.hermes_profile and listed["mine"]["hermes_profile"] is None
    assert listed["my_neko"]["based_on"] == {"id": NEKO, "name": "Neko"} and "origin" not in listed["my_neko"]
    assert not {"origin", "locally_changed", "based_on", "agent_name"} & set(listed["mine"])
