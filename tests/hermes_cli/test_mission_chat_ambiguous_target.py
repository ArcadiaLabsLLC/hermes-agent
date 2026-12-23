"""An agent's send to a bare persona id that names two copies is refused with both.

A BARE persona id (``dev``) names a persona, not an instance. When the persona
runs more than one live instance and the caller pinned none, the omitted-session
default resolver silently threads the message onto the canonical primary and
drops it for every sibling (live 2026-07-19: bare ``qa`` with two live ``qa``
instances landed only in ``personainst_qa``).
"""

from __future__ import annotations
from agent_runtime.chat_binding import add_instance

import json

from tests.agent_runtime.persona_instance_mint import mint_hidden_copy


def _seed_two_instances(monkeypatch, tmp_path, persona="dev"):
    """Fresh runtime root with two deliberate PLACEMENTS of ``persona``.

    The canonical operator channel (``personainst_dev``) is auto-ensured by
    ``ensure_for_personas``, but "placements shadow canonical" now drops it from
    the addressable candidate set whenever a placement of the persona is in
    scope. So a genuinely ambiguous bare-persona send needs TWO placements
    (``personainst_dev_agent_2`` + ``personainst_dev_agent_3``, both runtime-
    global here so both stay in scope) — canonical + one placement would instead
    auto-route to that single placement. These two placements are exactly the
    "two live siblings on the level" state the ambiguity defect proved.
    """
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import AgentStore
    from tests.agent_runtime.persona_samples import sample_persona

    cfg = load_agent_runtime_config()
    AgentStore().save(sample_persona(persona))
    store = PersonaInstanceStore()
    _ensure_hidden_copies(store, list(ensure_persisted_personas(cfg)))
    add_instance(store, persona_id=persona, placement_id="dev_agent_2", display_name=f"{persona} (2)")
    add_instance(store, persona_id=persona, placement_id="dev_agent_3", display_name=f"{persona} (3)")

    live = [i for i in store.list_all() if i.persona_id == persona]
    # canonical + two placements; the two placements are what the shadow leaves
    # addressable, and that is the ambiguous pair.
    assert len(live) == 3, f"expected canonical + two live {persona} placements, got {[i.id for i in live]}"
    return store


# --------------------------------------------------------------------------- #
# Refusal: bare persona id + more than one live instance                      #
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# Not refused: the caller already disambiguated, or there is only one instance #
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# The typed refusal + candidates surface through the agent_chat_send tool       #
# --------------------------------------------------------------------------- #


def test_agent_chat_send_tool_surfaces_ambiguous_target_with_candidates(tmp_path, monkeypatch):
    # Point 2 acceptance: the payload must surface through the TOOL result, not
    # just the CLI error — the relaying agent reads the tool result and needs the
    # @handles to retry.
    _seed_two_instances(monkeypatch, tmp_path)
    from tools import agent_chat_tool

    raw = agent_chat_tool.agent_chat_send(target="dev", message="briefing for dev")
    result = json.loads(raw)
    assert result["ok"] is False
    assert result["error_kind"] == "ambiguous_target"
    handles = {c["persona_instance_id"] for c in result["candidates"]}
    # Two placements are the candidates; the shadowed canonical row is not offered.
    assert handles == {"personainst_dev_agent_2", "personainst_dev_agent_3"}


# --------------------------------------------------------------------------- #
# Workspace-scoped candidate enumeration (D1)                                  #
#                                                                              #
# A BARE persona id is resolved only among the placements in the SENDER's      #
# workspace (plus runtime-global rows). Placements in other workspaces are not #
# counted, so a two-agent order does not fan out onto duplicate placements in  #
# unrelated workspaces. Explicit @handle targeting stays allowed cross-        #
# workspace. The typed ambiguous_target rejection is unchanged for genuine     #
# in-scope duplicates.                                                         #
# --------------------------------------------------------------------------- #


def _seed_dev_scoped(monkeypatch, tmp_path, placements, *, active="ws_home"):
    """Fresh runtime root with an ACTIVE workspace and ``dev`` placements.

    ``placements`` is ``[(placement_id, workspace_id), ...]`` for persona
    ``dev``. Every referenced workspace (and ``active``) is created with an
    explicit id and ``active`` is set active. The canonical ``personainst_dev``
    auto-ensured by ``ensure_for_personas`` is runtime-global (no workspace
    pointer), so it is always in scope.
    """
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.store import WorkspaceStore
    from agent_runtime.agents import AgentStore
    from tests.agent_runtime.persona_samples import sample_persona

    cfg = load_agent_runtime_config()
    AgentStore().save(sample_persona("dev"))
    ws_store = WorkspaceStore()
    for workspace_id in {active, *(wid for _, wid in placements)}:
        ws_store.create(name=workspace_id, workspace_id=workspace_id)
    ws_store.set_active(active)

    store = PersonaInstanceStore()
    _ensure_hidden_copies(store, list(ensure_persisted_personas(cfg)))
    for placement_id, workspace_id in placements:
        add_instance(store,
            persona_id="dev",
            placement_id=placement_id,
            workspace_id=workspace_id,
            display_name=placement_id,
        )
    return store


def test_sender_session_scopes_candidates_to_sender_workspace(tmp_path, monkeypatch):
    # The sender's chat-root session identifies the sender's workspace: the same
    # seed resolves differently with vs without it. Unit-level so the sender
    # session can be threaded directly (the CLI arg path has no sender session).
    from agent_runtime.agent_requests.chat_turn_target import _mission_chat_target_decision

    from agent_runtime.runtime_config import load_agent_runtime_config
    from agent_runtime.agents import ensure_persisted_personas
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.store import WorkspaceStore

    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    cfg = load_agent_runtime_config()
    ws_store = WorkspaceStore()
    for workspace_id in ("ws_home", "ws_a", "ws_b"):
        ws_store.create(name=workspace_id, workspace_id=workspace_id)
    ws_store.set_active("ws_home")  # active is neither sender's ws nor a target's

    store = PersonaInstanceStore()
    _ensure_hidden_copies(store, list(ensure_persisted_personas(cfg)))
    # TWO dev placements in ws_a (so the sender-scoped set stays ambiguous under
    # "placements shadow canonical"; canonical + one placement would auto-route)
    # plus one in ws_b that must never leak into ws_a's candidates.
    add_instance(store, persona_id="dev", placement_id="dev_ws_a_agent_2", workspace_id="ws_a", display_name="Dev A")
    add_instance(store, persona_id="dev", placement_id="dev_ws_a2_agent_2", workspace_id="ws_a", display_name="Dev A2")
    add_instance(store, persona_id="dev", placement_id="dev_ws_b_agent_2", workspace_id="ws_b", display_name="Dev B")
    # The sender lives in ws_a; its chat-root session id encodes its owner.
    sender = add_instance(store,
        persona_id="neko_supervisor", placement_id="sender_agent_2", workspace_id="ws_a", display_name="Sender"
    )
    sender_session = f"persona_chat_{sender.id}_{'a' * 12}"

    common = dict(
        instance_store=store,
        normalized_persona="dev",
        raw_persona_id="dev",
        persona_instance_id=None,
        session_id=None,
        relay_chain=(),
    )

    # No sender session → scope is the active workspace (ws_home): no ws_a/ws_b
    # placement is in scope, only the runtime-global canonical dev (no placement
    # shadows it here) → allowed.
    no_sender = _mission_chat_target_decision(**common, requested_by_session=None)
    assert no_sender.allowed is True

    # With the sender session → scope is the sender's workspace (ws_a): the two
    # ws_a placements are in scope and shadow the canonical dev → two candidates →
    # ambiguous, and the ws_b placement is excluded.
    scoped = _mission_chat_target_decision(**common, requested_by_session=sender_session)
    assert scoped.allowed is False
    assert scoped.error_kind == "ambiguous_target"
    handles = {c.instance_id for c in scoped.candidates}
    assert handles == {"personainst_dev_ws_a_agent_2", "personainst_dev_ws_a2_agent_2"}
    assert "personainst_dev" not in handles
    assert "personainst_dev_ws_b_agent_2" not in handles


# --------------------------------------------------------------------------- #
# Placements shadow canonical (the new contract)                              #
#                                                                              #
# When an in-scope PLACEMENT of a persona exists, its plumbing canonical row   #
# is shadowed: a bare persona id with exactly ONE in-scope placement is no     #
# longer ambiguous — it AUTO-ROUTES to that placement. With no in-scope        #
# placement the guard sees ZERO candidates (global canonicals are no longer    #
# advertised under a real scope) — still allowed, and the SEND falls back to   #
# the canonical channel until the global-row adoption migration retires it.    #
# --------------------------------------------------------------------------- #


def test_bare_persona_canonical_plus_one_in_scope_placement_auto_routes(tmp_path, monkeypatch):
    # Canonical dev + exactly one in-scope placement: the canonical is shadowed,
    # leaving one candidate, so the guard ALLOWS (evaluate_target auto-routes) and
    # the routing helper resolves the bare send onto the PLACEMENT, not canonical.
    from agent_runtime.agent_requests.chat_turn_target import (
        _mission_chat_bare_persona_target,
        _mission_chat_target_decision,
    )

    store = _seed_dev_scoped(monkeypatch, tmp_path, [("dev_agent_2", "ws_home")], active="ws_home")
    decision = _mission_chat_target_decision(
        instance_store=store,
        normalized_persona="dev",
        raw_persona_id="dev",
        persona_instance_id=None,
        session_id=None,
        relay_chain=(),
        requested_by_session=None,
    )
    assert decision.allowed is True
    assert (
        _mission_chat_bare_persona_target(store, normalized_persona="dev", requested_by_session=None)
        == "personainst_dev_agent_2"
    )


def test_bare_persona_canonical_with_no_placement_routes_to_canonical(tmp_path, monkeypatch):
    # No in-scope placement (the only placement is in another workspace): the
    # canonical row stays addressable, the guard allows, and the routing helper
    # returns None so the caller falls back to the canonical channel.
    from agent_runtime.agent_requests.chat_turn_target import (
        _mission_chat_bare_persona_target,
        _mission_chat_target_decision,
    )

    store = _seed_dev_scoped(monkeypatch, tmp_path, [("dev_far_agent_1", "ws_far")], active="ws_home")
    decision = _mission_chat_target_decision(
        instance_store=store,
        normalized_persona="dev",
        raw_persona_id="dev",
        persona_instance_id=None,
        session_id=None,
        relay_chain=(),
        requested_by_session=None,
    )
    assert decision.allowed is True
    assert (
        _mission_chat_bare_persona_target(store, normalized_persona="dev", requested_by_session=None)
        is None
    )


def _ensure_hidden_copies(store, personas, **_):
    from agent_runtime.agents import is_independent_agent_persona, is_runtime_persona

    for persona in personas:
        if is_runtime_persona(persona) and not is_independent_agent_persona(persona):
            mint_hidden_copy(persona, store=store)
    return store.list_all()
