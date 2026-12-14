"""Readiness on demand: a build readies Home's agent and the agents someone asked for.

Owner ruling 2026-11-22: "Agent readiness it should only ready the first one in
the drop down and then the rest on first message". Rows
RT-FU-THE-FIRST-AGENT-LIST-AFTER-AN-UPDATE-WAITS-SEVEN-SECONDS-ON-AGENT-READINESS,
RT-FU-THE-SNAPSHOT-WORKER-LOADS-EVERY-PLUGIN-TWICE-IN-ITS-FIRST-BUILD and
RT-FU-PERSONA-PREWARM-PAYS-SECONDS-FOR-EVERY-AGENT-TYPE (lane w1122g-readiness).

Named mutations, red recorded 2026-11-22, each alone, restored:
* ``sections.agents_readiness`` walking every agent (``in wanted`` -> ``True``)
  -> "a build walks only Home's agent and the readied ones" red;
* ``summaries._agent_summary`` resolving visibility for a not-checked row
  (``checked = True``) -> "a not-checked agent resolves no tools" red;
* ``persona_prewarm.request_persona_prewarm`` without ``mark_readied`` -> "a
  prewarm readies the agent for every later build" red;
* ``chat_turn._CHAT_VERBS`` message row without ``_ready_on_first_message``
  -> "an agent's first message readies it" red;
* ``skills_resolver._walk_skill_catalog`` without its process-home binding ->
  "a cold build loads the plugins once" red;
* ``readiness_demand.home_agent_candidates`` with Base before Neko -> "Home's
  agent is Neko, else Base, else the only agent" red;
* ``snapshot_worker.child.handle_build`` without ``recorded_readied`` -> "the
  worker builds with the serve's readied set" red.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent_runtime.chat_turn import readiness_demand
from agent_runtime.chat_turn import READINESS_NOT_CHECKED, home_agent_persona_id, readied_persona_ids


def _persona(persona_id: str, profile: str | None = None):
    from agent_runtime.vocabulary import AgentPersona

    return AgentPersona(
        id=persona_id,
        display_name=persona_id.replace("_", " ").title(),
        role="qa",
        model=None,
        provider=None,
        api_mode=None,
        system_prompt_path="",
        hermes_profile=profile,
    )


@pytest.fixture
def three_agents(isolate_agent_runtime_root):
    from agent_runtime.agents import AgentStore

    store = AgentStore()
    personas = [_persona("neko_supervisor"), _persona("base"), _persona("qa_helper")]
    for persona in personas:
        store.save(persona)
    return personas


def test_homes_agent_is_neko_else_base_else_the_only_agent():
    neko, base, other = _persona("neko_supervisor"), _persona("base"), _persona("qa_helper")
    assert home_agent_persona_id([base, other, neko]) == "neko_supervisor"
    assert home_agent_persona_id([other, base]) == "base"
    assert home_agent_persona_id([other, _persona("dev", profile="base")]) == "dev", "a Base by its profile"
    assert home_agent_persona_id([other]) == "qa_helper"
    assert home_agent_persona_id([other, _persona("dev")]) is None, "no Neko, no Base, two agents: no guess"


def test_a_prewarm_readies_the_agent_for_every_later_build(three_agents, monkeypatch):
    from agent_runtime.chat_turn import persona_prewarm

    monkeypatch.setattr(persona_prewarm._PREWARMS.worker, "start", lambda: False)
    outcome = persona_prewarm.request_persona_prewarm({"persona_id": "qa_helper"})
    assert outcome.refusal is None
    assert "qa_helper" in readied_persona_ids()
    assert persona_prewarm._PREWARMS.publishes("qa_helper"), "the first ask publishes the readied row"
    persona_prewarm._PREWARMS.reset()


def test_an_agents_first_message_readies_it(three_agents, monkeypatch):
    from agent_runtime.chat_turn import chat_turn
    from agent_runtime.chat_turn import persona_prewarm
    from agent_runtime.serve.rpc.serve_rpc import chat

    monkeypatch.setattr(persona_prewarm._PREWARMS.worker, "start", lambda: False)
    monkeypatch.setattr(
        chat_turn, "_perform_chat_turn",
        lambda params, **_: SimpleNamespace(refusal=None, result={"accepted": True}),
    )
    reply = chat._runtime_chat_message("r1", {"persona_id": "base", "message": "hi", "turn_request_id": "t"})
    assert "error" not in reply
    assert "base" in readied_persona_ids()
    persona_prewarm._PREWARMS.reset()


def test_the_readied_row_is_a_merge_carrying_the_walked_readiness(three_agents):
    from agent_runtime.store import EventLog
    from agent_runtime.agents import emit_persona_readied

    log = EventLog()
    assert emit_persona_readied(log, three_agents[1]) is True
    patch = [event for event in log.tail(20) if event.type == "state.patched"][-1].payload
    assert patch["entity"] == "persona" and patch["id"] == "base"
    assert patch["op"] == "upsert" and not patch.get("created"), "a merge onto the held row"
    assert patch["changed"]["profile_readiness"] != READINESS_NOT_CHECKED
    assert patch["changed"]["home_agent"] is False


def test_a_cold_build_loads_the_plugins_once(tmp_path, monkeypatch):
    """The catalog walk runs under the process home whichever persona's home is bound."""

    from hermes_constants import get_hermes_home, reset_hermes_home_override, set_hermes_home_override

    from agent_runtime.prompt_observability import skills_resolver

    process_home = tmp_path / "process-home"
    persona_home = tmp_path / "process-home" / "profiles" / "neko"
    persona_home.mkdir(parents=True)
    monkeypatch.setenv("HERMES_HOME", str(process_home))
    homes: list[str] = []
    token = set_hermes_home_override(persona_home)
    try:
        skills_resolver._walk_skill_catalog(lambda: homes.append(str(get_hermes_home())) or [])
        assert str(get_hermes_home()) == str(persona_home), "the persona binding is put back"
    finally:
        reset_hermes_home_override(token)
    assert homes == [str(process_home)]


@pytest.fixture(autouse=True)
def _fresh_demand():
    readiness_demand._reset()
    yield
    readiness_demand._reset()
