"""The chat-side capability account: ``capability_block_for_persona``.

It does the lookups one mission-chat turn needs — the stored permission posture,
the chat-lane drops, the terminal-envelope view — then calls the pure
:func:`resolve_capability_block`. Every lookup is a store read or pure policy, so
this is a store. ``chat_lane_bundle`` resolves the account through here; the
console's ``hud.capability`` renders it.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from agent_runtime.chat_tools.chat_lane_toolsets import DROP_KIND_SKILL, DROP_KIND_TOOL, DROP_KIND_TOOLSET
from agent_runtime.vocabulary import permission_mode_is_unbounded

__layer__ = "stores"


#: Which bucket of the capability block each chat-lane drop kind fills (rule
#: 12: routing is data). A kind not listed is skipped by the ``.get`` miss —
#: exactly the ``else: continue`` the ladder this replaced carried.
_DROP_BUCKETS: Mapping[str, str] = {
    DROP_KIND_TOOLSET: "toolsets_dropped",
    DROP_KIND_TOOL: "tools_dropped",
    DROP_KIND_SKILL: "skills_dropped",
}

#: Drop kinds whose ``restorable_via`` is a ROOT ``config.yaml`` key, the only
#: kind the "Dropped on this lane" line's restore clause may name. A skill drop's
#: ``restorable_via`` is a key in the skill's own SKILL.md (R6), so it rides
#: its own line instead of being reported as a config setting.
_CONFIG_RESTORED_KINDS = frozenset({DROP_KIND_TOOLSET, DROP_KIND_TOOL})


def resolve_capability_block(
    *,
    drops: Iterable[Any] = (),
    envelope: dict[str, Any] | None = None,
    permission_mode: str | None = None,
    permission_source: str | None = None,
    surface: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble this lane's capability account: what was DROPPED, what is REFUSED.

    Pure: both inputs are already-resolved
    facts produced by their own authorities, and this module renders them — it
    resolves no policy of its own.

    * ``drops`` — :class:`agent_runtime.chat_tools.chat_lane_toolsets.ChatLaneDrop` values
      from ``chat_lane_scope.chat_lane_capability_drops`` (G5). Each carries the
      exact root-config key that un-excludes it, which is the whole point of the
      row: the reader can act without reading source.
    * ``envelope`` — the side-effect-free
      ``terminal_envelope.explain_terminal_envelope`` view. Its ``refused`` set
      is split into the operator-grantable classes and the hard floor, because
      telling an agent to ask for a grant that cannot exist would be a new lie
      (the same reasoning that made ``envelope_command_not_grantable`` a
      distinct refusal code).

    * ``permission_mode`` / ``permission_source`` — the posture this turn
      resolved. Since the 2026-08-09 ruling made ``unbounded`` the runtime
      DEFAULT, silence is no longer honest for it: an empty block used to mean
      "nothing was taken away", which a reader could only interpret against an
      assumed bounded baseline. The posture is stated explicitly instead.

    * ``surface`` — the cost layer's receipt (``agent_runtime.chat_tools.tool_surface.ToolSurface.receipt``,
      toolvis slice 4): how many callable tools ride the ``tool_search`` listing instead of
      the schema, and how many this process cannot run. Without it the agent was told
      ``unbounded``, saw a short schema, and read a deferred tool as an absent one.

    Returns ``{}`` when there is genuinely nothing to account for — a bounded
    lane with no drops and an ungoverned lane refuse nothing, so neither pays a
    line. Honest silence, not a noise block.
    """

    block: dict[str, Any] = {}

    if permission_mode_is_unbounded(permission_mode):
        block["posture"] = {
            "permission_mode": str(permission_mode or "").strip(),
            "permission_source": str(permission_source or "").strip(),
        }

    dropped: dict[str, list[str]] = {bucket: [] for bucket in _DROP_BUCKETS.values()}
    restorable: list[str] = []
    for drop in drops or ():
        subject = str(getattr(drop, "subject", "") or "").strip()
        bucket = _DROP_BUCKETS.get(getattr(drop, "kind", None))
        if not subject or bucket is None:
            continue
        dropped[bucket].append(subject)
        if getattr(drop, "kind", None) not in _CONFIG_RESTORED_KINDS:
            continue
        key = str(getattr(drop, "restorable_via", "") or "").strip()
        if key and key not in restorable:
            restorable.append(key)
    block.update({bucket: subjects for bucket, subjects in dropped.items() if subjects})
    if restorable:
        # One persona ⇒ one key in practice; the list shape keeps the block
        # honest if a future dropper ever restores through a different setting.
        block["restorable_via"] = restorable

    if isinstance(surface, Mapping):
        block.update(surface_buckets(surface))

    if isinstance(envelope, dict) and envelope.get("governed"):
        grantable = {
            str(name) for name in (envelope.get("grantable_command_classes") or ())
        }
        refused = [str(name) for name in (envelope.get("refused") or ())]
        granted = [str(name) for name in (envelope.get("granted") or ())]
        issues = [row for row in (envelope.get("grant_issues") or ()) if isinstance(row, dict)]
        refused_grantable = [name for name in refused if name in grantable]
        refused_hard_floor = [name for name in refused if name not in grantable]
        if granted or refused or issues:
            envelope_block: dict[str, Any] = {
                "lane": str(envelope.get("lane") or "").strip(),
                "role": str(envelope.get("role") or "").strip(),
                "config_key": str(envelope.get("config_key") or "").strip(),
            }
            if granted:
                envelope_block["granted"] = granted
            if refused_grantable:
                envelope_block["refused_grantable"] = refused_grantable
            if refused_hard_floor:
                envelope_block["refused_hard_floor"] = refused_hard_floor
            if issues:
                envelope_block["grant_issues"] = issues
            block["envelope"] = envelope_block

    return block


def surface_buckets(surface: Mapping[str, Any]) -> dict[str, Any]:
    """The ``deferred`` / ``unavailable`` buckets, from the receipt's own rows and counts.

    ``deferred.count`` is the receipt's ``counts.deferred`` — the non-MCP deferred names —
    and the admitted MCP servers' deferred names ride apart as ``deferred.mcp_count``: one
    definition for the HUD and the prompt record, which read the SAME settled receipt (the
    factory's, after MCP admission and the constructor's extras).
    """

    buckets: dict[str, Any] = {}
    # Schema v2 carries the admitted MCP servers' names under ``mcp``; the agent's line counts both.
    mcp = surface.get("mcp") if isinstance(surface.get("mcp"), Mapping) else {}

    def _rows(state: str) -> dict[str, Any]:
        rows = {}
        for part in (surface, mcp):
            group = part.get(state)
            if isinstance(group, Mapping):
                rows.update(group)
        return rows

    deferred = _rows("deferred")
    if deferred:
        restorable: list[str] = []
        for row in deferred.values():
            via = str((row or {}).get("restorable_via") or "").strip() if isinstance(row, Mapping) else ""
            if via and via not in restorable:
                restorable.append(via)
        core = surface.get("deferred") if isinstance(surface.get("deferred"), Mapping) else {}
        mcp_deferred = mcp.get("deferred") if isinstance(mcp.get("deferred"), Mapping) else {}
        buckets["deferred"] = {"count": len(core), "via": "tool_search", "restorable_via": restorable}
        if mcp_deferred:
            buckets["deferred"]["mcp_count"] = len(mcp_deferred)
    unavailable = _rows("unavailable")
    if unavailable:
        buckets["unavailable"] = {"count": len(unavailable)}
    return buckets


def capability_block_for_persona(
    persona: Any,
    *,
    session_id: str | None = None,
    permission_mode: str | None = None,
    lane: str | None = None,
) -> dict[str, Any]:
    """Chat-side convenience: resolve both capability accounts for one persona.

    The wrapper twin of :func:`situational_hud_for_instance` — it does the
    lookups a single mission-chat turn needs, then calls the same pure
    :func:`resolve_capability_block` (one authority). Both halves resolve the
    SAME functions the turn itself resolves (``chat_lane_capability_drops`` is
    the accounting twin of ``_enabled_toolsets_for_chat``;
    ``explain_terminal_envelope`` reads the same grants
    ``envelope_decision`` will), so what the agent is told and what the runtime
    then does cannot disagree.

    The two halves degrade INDEPENDENTLY: a fault resolving the drops must not
    blank the envelope posture, and vice versa. Best-effort overall — the
    capability account decorates a turn, it never blocks one.

    The cost layer's split (deferred / unavailable) is NOT resolved here: this
    account is memoized with the chat-lane bundle, and the split is per turn —
    the tool form's owner settles it on the actor after MCP admission and the
    constructor's extras. The turn joins the two (``runtime_hud.with_tool_surface``
    over ``chat_lane_tool_form.settled_surface_receipt``).
    """

    if persona is None:
        return {}

    # The posture this turn runs under. Resolved through the ONE chokepoint (a
    # caller-supplied ``permission_mode`` still wins, for the hypothetical
    # ``persona tool-diff --permission-mode`` preview) and threaded into BOTH
    # halves: the envelope view is mode-aware since 2026-08-09, so reading it
    # without the mode would tell the agent classes are refused that its very
    # next command would run.
    mode = str(permission_mode or "").strip()
    source = ""
    if not mode:
        try:
            from agent_runtime.chat_tools.tool_permissions import permission_options_for_chat

            resolved = permission_options_for_chat(persona, session_id=session_id)
            mode = str(resolved.permission_mode or "")
            source = str(resolved.permission_source or "")
        except Exception:
            mode = ""

    drops: tuple[Any, ...] = ()
    try:
        # Deferred: ``persona_runtime`` pulls the runtime graph (and imports this
        # module's siblings), so a module-level import here would be circular.
        from agent_runtime.chat_tools.chat_lane_scope import chat_lane_capability_drops

        drops = chat_lane_capability_drops(
            persona, session_id=session_id, permission_mode=permission_mode
        )
    except Exception:
        drops = ()

    envelope: dict[str, Any] | None = None
    try:
        from agent_runtime.chat_tools.terminal_envelope.classes import LANE_MISSION_CHAT
        from agent_runtime.chat_tools.terminal_envelope.decision import explain_terminal_envelope
        from agent_runtime.chat_tools.terminal_envelope.records import scope_for_persona

        envelope = explain_terminal_envelope(
            role=scope_for_persona(persona).role,
            lane=str(lane or "").strip() or LANE_MISSION_CHAT,
            permission_mode=mode,
        )
    except Exception:
        envelope = None

    return resolve_capability_block(
        drops=drops,
        envelope=envelope,
        permission_mode=mode,
        permission_source=source,
    )
