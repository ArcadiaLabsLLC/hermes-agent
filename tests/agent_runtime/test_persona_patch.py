"""The ``persona`` patch every ``persona.updated`` rides beside.

Row RT-FU-ADDING-AN-AGENT-SENDS-EVERY-OPEN-ETERNIA-A-FULL-REFRESH (review
w1118a.63 D2): an agent create writes the new agent's own persona, and its
``persona.updated`` demoted every add to a full core. The event is never covered
bare — it pairs with a ``persona`` patch, and only a declaring client may fold it.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import pytest

from agent_runtime.store import load_agent_runtime_config
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import AgentPersona
from agent_runtime.patch_coverage import (
    HISTORICAL_FOLD_ENTITIES,
    batch_is_patch_coverable,
    event_required_fold_tokens,
)
from agent_runtime.agents import PERSONA_ENTITY
from agent_runtime.store import PATCH_OP_REFRESH, STATE_PATCHED_EVENT_TYPE
from agent_runtime.agents import AgentStore

_DIGEST = "0123456789abcdef01234567"
_COPY_ID = f"agent_{_DIGEST}"


@pytest.fixture
def delta_patches_on(monkeypatch):
    def _loader(*args, **kwargs):
        cfg = load_agent_runtime_config(*args, **kwargs)
        cfg.read_model.delta_patches = True
        return cfg

    monkeypatch.setattr("agent_runtime.store.state_patch_rows.load_root_runtime_config", _loader)


def _copy_persona() -> AgentPersona:
    """The record ``create_independent_agent`` writes: ``agent_<digest>`` on ``agent-<digest>``."""

    return AgentPersona(
        id=_COPY_ID,
        display_name="Copied Agent",
        role="agent",
        model="gpt-test",
        provider="openai-codex",
        api_mode="codex_responses",
        system_prompt_path="",
        hermes_profile=f"agent-{_DIGEST}",
    )


def _save_batch(persona: AgentPersona):
    before = [offset for offset, _ in EventLog().iter_from_offset(0)]
    AgentStore().save(persona)
    seen = set(before)
    return [event for offset, event in EventLog().iter_from_offset(0) if offset not in seen]


def test_a_persona_edit_pairs_with_a_refresh_and_keeps_its_full_core(delta_patches_on, isolate_agent_runtime_root):
    """An edit moves rows the catalog row cannot carry, so its batch demotes for everyone.

    MUTATION: emit the create upsert for every save (drop ``not stored`` from the
    ``created`` condition) — the edit's batch becomes coverable and this goes red.
    """

    AgentStore().save(_copy_persona())
    batch = _save_batch(replace(AgentStore().get(_COPY_ID), display_name="Renamed Agent"))

    assert [event.type for event in batch] == [STATE_PATCHED_EVENT_TYPE, "persona.updated"]
    assert batch[0].payload["op"] == PATCH_OP_REFRESH
    assert not batch_is_patch_coverable(batch, fold_entities=HISTORICAL_FOLD_ENTITIES | {PERSONA_ENTITY})


def test_a_template_personas_first_record_pairs_with_a_refresh(delta_patches_on, isolate_agent_runtime_root):
    """A non-copy persona also moves ``available_personas``, which the row cannot say.

    MUTATION: make ``persona_create_is_foldable`` answer True — this goes red.
    """

    batch = _save_batch(replace(_copy_persona(), id="plain_template", hermes_profile="plain-template"))

    assert batch[0].payload["op"] == PATCH_OP_REFRESH


def test_persona_updated_needs_the_persona_token():
    """The event free-rides only beside a client that folds its pair.

    MUTATION: drop the ``persona.updated`` entry from
    ``TOKEN_GATED_DOMAIN_EVENT_TYPES`` — the required set goes empty.
    """

    event = type("E", (), {"type": "persona.updated", "payload": {"persona_id": "x"}})()
    assert event_required_fold_tokens(event) == frozenset({PERSONA_ENTITY})


def test_every_persona_updated_rides_beside_its_persona_patch():
    """The one emitter of ``persona.updated`` is the paired helper.

    A second emitter that appended the event bare would let a declaring client
    promote a batch whose persona change nothing carries. MUTATION: put
    ``emit_store_event(..., "persona.updated", ...)`` back in ``AgentStore.save`` or
    ``agent_copy_delete`` — this goes red.
    """

    root = Path(__file__).resolve().parents[2]
    allowed = {
        "agent_runtime/agents/identity/persona_patch.py",  # the paired emitter
        "agent_runtime/vocabulary/event_contracts.py",  # the contract
        "agent_runtime/patch_coverage.py",  # the coverage tables
    }
    literal = re.compile(r"""["']persona\.updated["']""")
    offenders = sorted(
        str(path.relative_to(root)).replace("\\", "/")
        for folder in ("agent_runtime", "hermes_cli", "gateway", "tui_gateway")
        for path in (root / folder).rglob("*.py")
        if literal.search(path.read_text(encoding="utf-8", errors="replace"))
        and str(path.relative_to(root)).replace("\\", "/") not in allowed
    )
    assert offenders == []


