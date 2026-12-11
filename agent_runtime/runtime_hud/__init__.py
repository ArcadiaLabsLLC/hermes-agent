"""Runtime situational HUD — the single projection the operator's Mission Control
runtime HUD strip and the agent's chat turn both render, so operator and agent
reason from the identical picture ("parity so the AI and I are on the same page").

The launcher `MissionRuntimeHudStrip` shows the operator: the scope (realm ·
workspace), the bound mission (title · state · threads), the selected lane
(identity · liveness · steer handle), the on-level roster and the rest of
``fields.HUD_FIELDS`` (steering, board, installs, turn budget, capability).
Historically none of that reached the model: the mission-chat turn composed only
identity + rules + optional surface/skill prompts, so the agent was blind to
everything the operator saw.

This module is the one authority. `resolve_situational_hud` assembles the typed
snapshot from already-loaded runtime facts (pure — no I/O, unit-testable);
`render_situational_hud_block` renders it into the compact ``## Runtime Situation``
prompt block injected into the chat turn. The snapshot exposes the same dict on
each per-instance prompt context so the launcher renders exactly what is fed.

The stage/QA-gate ``mission_hud`` slice is GONE (S19). Mission context is now
limited to the persisted lane ``goal_id`` and the count of addressable lanes
sharing it; retired task-store title/state projections are not reconstructed.

Two delivery lanes, one authority
---------------------------------
The HUD has a HASHED BODY and a VOLATILE TAIL, and which one a fact rides is a
contract, not a style choice:

* **Body** — `render_situational_hud_block`. Stable facts (scope, mission, lane,
  steering, roster). Hashed into `situational_hud_revision`, so an unchanged
  picture is delivered as a compact ``unchanged`` stub instead of a re-snapshot.
* **Tail** — `render_runtime_context_envelope(volatile_content=…)`, emitted on
  EVERY delivery (snapshot, unchanged, and unavailable alike). Facts that must
  be true THIS turn: the wall budget (`turn_budget.render_turn_budget_line`),
  the MCP admission denials (`mcp_admission.render_mcp_admission_line`), and
  this lane's capability account (`render_capability_block` — what the chat-lane
  cost policy dropped and what the terminal envelope will refuse). Which lane a
  fact rides is declared ONCE, as ``volatile`` on its :class:`HudField` row in
  ``HUD_FIELDS``; the revision hash and the body renderer both derive from that
  one declaration (:func:`stable_hud_fields`), so a cached body cannot show a
  stale countdown or a stale capability claim.

The tail itself is composed by ``agent_runtime.volatile_tail``: contributors
register by name with a byte budget, and an over-budget contribution is
truncated or dropped WITH an in-band note plus a typed accounting row — never
silently.

The package map (rule 16)
-------------------------
Entry points, and the modules an agent opens to follow each:

* the chat turn's HUD (``mission_chat_turn_context``) -> ``ambient`` ->
  ``hud`` -> ``fields``;
* the observability frame (``prompt_observability/snapshot_frame``) ->
  ``hud.resolve_situational_hud`` + ``ambient.installs_block``;
* the capability account (``chat_lane_bundle``) -> ``capability_account`` ->
  ``capability``;
* the envelope round-trip (``persona_chat_history/curation``,
  ``persona_chat_continuity``, ``mission_chat_turn_context``) -> the vocabulary's ``row_envelopes``
  (moved down 2026-12-11: the grammar is read by chat history, continuity and skills, not only the HUD).

Modules, lowest layer first (no module imports one above it — W0-G6):

==========  ======  =======================================================
module      layer   owns
==========  ======  =======================================================
fields      models  VOCABULARY/TABLE: ``HudField`` / ``HUD_FIELDS`` — the ONE
                    declaration of which lane a key rides;
                    ``stable_hud_fields``; the revision hash; the two caps
hud         policy  ``resolve_situational_hud`` and its block builders;
                    ``render_situational_hud_block`` (the hashed body)
capability  policy  ``resolve_capability_block`` + ``render_capability_block``
capability_account
            stores  ``capability_block_for_persona`` (the permission posture,
                    the chat-lane drops, the envelope view)
ambient     lanes   the I/O wrappers: ``situational_hud_for_instance``,
                    the board digest, the paired-install rows
==========  ======  =======================================================

Stores written: none (``ambient`` READS the persona, workspace, realm, board
and peer stores). The ``chat_lane_bundle`` <-> ``runtime_hud`` cycle stays lazy
on both sides and lives in ``capability_account`` only — no policy module names
``chat_lane_bundle``.
"""

from __future__ import annotations

from agent_runtime.runtime_hud import (  # every family, lowest layer first
    fields,
    hud,
    capability,
    capability_account,
    ambient,
)
from agent_runtime.runtime_hud.fields import (
    CAPABILITY_HUD_KEY,
    HUD_FIELDS,
    SITUATIONAL_HUD_CAPABILITY_CAP,
    SITUATIONAL_HUD_ROSTER_CAP,
    HudField,
    is_volatile_hud_key,
    situational_hud_revision,
    stable_hud_fields,
)
from agent_runtime.runtime_hud.hud import render_situational_hud_block, resolve_situational_hud
from agent_runtime.runtime_hud.capability import (
    render_capability_block,
    resolve_capability_block,
    with_tool_surface,
)
from agent_runtime.runtime_hud.capability_account import capability_block_for_persona
from agent_runtime.runtime_hud.ambient import (
    installs_block,
    lane_workspace_for_instance,
    situational_hud_for_instance,
)

__layer__ = "lanes"

__all__ = [
    "CAPABILITY_HUD_KEY",
    "HUD_FIELDS",
    "SITUATIONAL_HUD_CAPABILITY_CAP",
    "SITUATIONAL_HUD_ROSTER_CAP",
    "HudField",
    "capability_block_for_persona",
    "installs_block",
    "is_volatile_hud_key",
    "lane_workspace_for_instance",
    "render_capability_block",
    "render_situational_hud_block",
    "resolve_capability_block",
    "resolve_situational_hud",
    "situational_hud_for_instance",
    "situational_hud_revision",
    "stable_hud_fields",
    "with_tool_surface",
]
