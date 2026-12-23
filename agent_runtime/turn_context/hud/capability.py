"""The agent-visible lines of this lane's capability account: what the cost policy DROPPED, what the envelope REFUSES.

``chat_tools.capability_block`` assembles the account; ``with_tool_surface`` joins the turn's settled tool
surface to it and ``render_capability_block`` writes the volatile tail's lines.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from agent_runtime.tool_guards import ENVELOPE_DECISION_LOG
from agent_runtime.chat_tools import surface_buckets
from agent_runtime.turn_context.hud.fields import SITUATIONAL_HUD_CAPABILITY_CAP, section

__layer__ = "policy"


def _capped(names: Iterable[Any]) -> tuple[list[str], int]:
    """Order-preserving dedupe, capped; returns the kept names and the overflow."""

    kept: list[str] = []
    seen: set[str] = set()
    for item in names or ():
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        kept.append(text)
    if len(kept) <= SITUATIONAL_HUD_CAPABILITY_CAP:
        return kept, 0
    return kept[:SITUATIONAL_HUD_CAPABILITY_CAP], len(kept) - SITUATIONAL_HUD_CAPABILITY_CAP


def _names(names: Iterable[Any]) -> str:
    kept, overflow = _capped(names)
    text = ", ".join(kept)
    return f"{text} (+{overflow} more)" if overflow else text


def with_tool_surface(
    capability: Mapping[str, Any] | None, surface: Mapping[str, Any] | None
) -> dict[str, Any]:
    """``capability`` plus the ``deferred`` / ``unavailable`` buckets of ``surface``, as a NEW dict.

    The capability account is resolved at bundle build and memoized with the bundle; the
    cost layer's receipt is per turn (the tool form's owner settles it on the actor), so the
    two are joined here, per turn, never inside the memoized account. ``surface`` ``None``
    (no settled receipt yet — a cold actor, a CLI one-shot) or a ``not_computed`` receipt
    leaves the account as it was: the HUD loses the deferred line, never the turn.
    """

    block = dict(capability or {})
    if not isinstance(surface, Mapping) or surface.get("state") == "not_computed":
        return block
    block.update(surface_buckets(surface))
    return block


def render_capability_block(capability: dict[str, Any] | None) -> str:
    """Render the agent-visible capability lines for the volatile envelope tail.

    Two bullets at most, in the same list grammar as
    ``turn_budget.render_turn_budget_line`` and
    ``mcp_admission.render_mcp_admission_line``, because they ride the same tail.

    This is the whole point of the slice: the drops and the envelope refusals
    were already computed and already typed, and the agent still could not SEE
    them — so "I have no terminal" read to the model as an unexplained absence
    and it improvised (the failure class the MCP row was written to retire,
    recurring; see the lane gap audit §6 / G5). Each line therefore states the
    fact, names the ONE authority that could change it, and closes the
    improvisation door explicitly.

    Returns ``""`` for an empty account, so a lane with nothing to report pays
    nothing.
    """

    if not isinstance(capability, dict) or not capability:
        return ""

    lines: list[str] = []

    posture = section(capability, "posture")
    if posture:
        mode = str(posture.get("permission_mode") or "").strip()
        source = str(posture.get("permission_source") or "").strip()
        origin = (
            "runtime default"
            if source in ("", "runtime_default")
            else f"source: {source}"
        )
        lines.append(
            f"- No lane restrictions: permission mode '{mode}' ({origin}). Every tool this "
            "runtime registers is on your schema, and the terminal envelope's gated command "
            "classes are granted by this mode rather than by a per-role config grant. Every "
            "such command is RECEIPTED with the mode that allowed it "
            f"({ENVELOPE_DECISION_LOG}) — you are trusted and audited, so act, and keep the "
            "confirmation pause for destructive or irreversible steps."
        )

    toolsets = capability.get("toolsets_dropped") or []
    tools = capability.get("tools_dropped") or []
    if toolsets or tools:
        parts: list[str] = []
        if toolsets:
            parts.append(f"toolset{'' if len(toolsets) == 1 else 's'} {_names(toolsets)}")
        if tools:
            parts.append(f"tool{'' if len(tools) == 1 else 's'} {_names(tools)}")
        keys = capability.get("restorable_via") or []
        restore = (
            f" Only an OPERATOR can restore one, with `{_names(keys)}` in the ROOT "
            "config.yaml."
            if keys
            else ""
        )
        lines.append(
            f"- Dropped on this lane: {' · '.join(parts)}. By design — a per-turn "
            "schema-cost cut applied AFTER role and permission resolution, so it is "
            "NOT a permission problem and no permission mode you can reach restores "
            f"it.{restore} Report the absence plainly; do not hunt for a mode and do "
            "not improvise a workaround."
        )

    skills = capability.get("skills_dropped") or []
    if skills:
        lines.append(
            f"- Skill{'' if len(skills) == 1 else 's'} {_names(skills)} "
            f"{'is' if len(skills) == 1 else 'are'} assigned to you but not available on "
            "this lane: the skill's own SKILL.md (`metadata.hermes.surfaces` / `modes`) "
            "excludes it, so it is not in your skills index and skill_view refuses it. By "
            "design, NOT a permission problem — only an operator editing that manifest "
            "changes it. Report the absence plainly; do not improvise the skill's steps."
        )

    deferred = section(capability, "deferred")
    if deferred and (deferred.get("count") or deferred.get("mcp_count")):
        count = int(deferred.get("count") or 0)
        mcp_count = int(deferred.get("mcp_count") or 0)
        mcp_part = f" (and {mcp_count} MCP tool{'' if mcp_count == 1 else 's'})" if mcp_count else ""
        lines.append(
            f"- {count} tool{'' if count == 1 else 's'} deferred{mcp_part}, reachable through tool_search "
            "(find it, then call it with tool_call); nothing is missing. A tool you do not see in "
            "your schema is deferred before it is absent — search before you report it."
        )
    unavailable = section(capability, "unavailable")
    if unavailable and unavailable.get("count"):
        count = int(unavailable["count"])
        lines.append(
            f"- {count} declared tool{'' if count == 1 else 's'} cannot run in this process (a "
            "backend swap or an unmet requirement) — not a permission problem; report it plainly."
        )

    envelope = section(capability, "envelope")
    if envelope:
        who = ", ".join(
            part
            for part in (
                f"role {envelope['role']}" if envelope.get("role") else "",
                f"lane {envelope['lane']}" if envelope.get("lane") else "",
            )
            if part
        )
        bits: list[str] = []
        granted = envelope.get("granted") or []
        bits.append(f"granted {_names(granted)}" if granted else "no class granted")
        refused_grantable = envelope.get("refused_grantable") or []
        if refused_grantable:
            key = envelope.get("config_key") or ""
            via = f" — operator-grantable via `{key}`" if key else " — operator-grantable"
            bits.append(f"refused {_names(refused_grantable)}{via}")
        refused_hard_floor = envelope.get("refused_hard_floor") or []
        if refused_hard_floor:
            bits.append(
                f"hard floor no config lifts: {_names(refused_hard_floor)}"
            )
        issues = envelope.get("grant_issues") or []
        if issues:
            bits.append(
                f"{len(issues)} grant-config issue"
                f"{'' if len(issues) == 1 else 's'} — the stanza grants less than it reads"
            )
        lines.append(
            f"- Terminal envelope ({who}): " + "; ".join(bits) + ". A refusal is "
            "final for this turn — relay it to the operator, never retry, reword or "
            "split the command."
        )

    return "\n".join(lines)
