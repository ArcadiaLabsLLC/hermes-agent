"""An operator's permission verbs: preview what a persona's chat may use under a mode, and set a chat's mode.

The answers the harness CLI prints (``persona tool-diff`` / ``persona permission set``). The caller resolves the persona; a profile
conversation (``profile:<name>``) has no persona and previews only its mode and the names that mode blocks.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import agent_runtime.chat_tools.chat_lane_bundle as lane_bundles
import agent_runtime.chat_tools.tool_surface as tool_surface
from agent_runtime.chat_tools.terminal_envelope_explain import explain_persona_terminal_envelope
from agent_runtime.chat_tools.tool_blocks import AllToolsBut
from agent_runtime.chat_tools.tool_names import reading_tools
from agent_runtime.chat_tools.tool_permissions import (
    ChatToolPermissionStore,
    default_permission_mode,
    extra_blocked_tools_for_permission_mode,
    permission_state_for_chat,
    permission_state_for_subject,
)
from agent_runtime.chat_tools.tool_visibility import ToolVisibilityOptions, resolve_tool_visibility
from agent_runtime.chat_tools.toolset_census import undeclared_registered_toolsets
from agent_runtime.mcp import HARNESS_LANE
from agent_runtime.vocabulary import PERMISSION_MODE_READ_ONLY

__layer__ = "lanes"  # it reads the terminal envelope's explanation (lanes)


def profile_permission_preview(subject: str, *, session_id: str, permission_mode: str = "") -> dict[str, Any]:
    """A PROFILE conversation's preview (D2.07 decision 7): the mode and its blocked names, no persona
    toolset to diff. A requested mode previews that mode; none previews the record."""

    state = permission_state_for_subject(subject, session_id=session_id)
    requested = str(permission_mode or "").strip()
    if requested:
        state = {**state, "mode": requested, "source": "cli_preview",
                 "blocked_tools": extra_blocked_tools_for_permission_mode(requested)}
    return {"ok": True, "permission_state": state}


def persona_tool_diff(
    persona: Any,
    *,
    session_id: str | None,
    permission_mode: str = "",
    repo_scope: str | None = None,
    workdir: str | None = None,
    explain_mcp: bool = False,
    explain_envelope: bool = False,
    profile_readiness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """What ``persona``'s chat may use under ``permission_mode`` (the runtime default when blank).

    ``tool_visibility`` (with the chat lane's drops accounted for), the plugin
    toolsets no declaration names, the ``tool_surface`` split (eager, deferred, unavailable), and on request
    the MCP admission and the terminal envelope this persona's mission-chat lane would get.
    """

    from agent_runtime.mcp import LANE_MISSION_CHAT, resolve_mcp_admission
    from agent_runtime.chat_tools.persona_profiles import declared_lane_toolsets

    # No mode => the RUNTIME DEFAULT, so the preview describes what a real turn gets.
    mode = str(permission_mode or "").strip() or default_permission_mode()
    visibility = resolve_tool_visibility(
        persona,
        ToolVisibilityOptions(
            permission_mode=mode,
            permission_source="cli_preview",
            repo_scope=repo_scope,
            workdir=workdir,
            session_id=session_id,
            blocked_tool_names=extra_blocked_tools_for_permission_mode(mode),
            entry_point_lane=HARNESS_LANE,
            # G5: account for what the CHAT lane takes away under the asked mode (accounting only).
            chat_lane_capability_drops=lane_bundles.chat_lane_capability_drops(
                persona, session_id=session_id, permission_mode=mode
            ),
        ),
        profile_readiness=profile_readiness,
    )
    data: dict[str, Any] = {"ok": True, "tool_visibility": visibility}
    data["undeclared_registered_toolsets"] = list(
        undeclared_registered_toolsets([declared_lane_toolsets(persona)])
    )
    surface = preview_tool_surface(persona, session_id, mode, visibility)
    data["tool_surface"] = surface
    counts = surface.get("counts") or {}
    for state in ("eager", "deferred", "unavailable"):
        visibility[f"{state}_tool_count"] = counts.get(state)
    # resolve_mcp_admission is pure policy: it never connects to or registers a server.
    if explain_mcp:
        data["mcp_admission"] = resolve_mcp_admission(
            persona, lane=LANE_MISSION_CHAT, permission_mode=mode
        ).explain()
    if explain_envelope:
        data["terminal_envelope"] = explain_persona_terminal_envelope(
            persona, session_id=session_id, permission_mode=mode
        )
    return data


def preview_tool_surface(persona: Any, session_id: str | None, permission_mode: str, visibility: dict) -> dict:
    """The surface receipt for this persona's chat lane, or a typed ``not_computed`` row.

    Input: ``chat_lane_bundle(...).tool_contract()`` (the exact lists the factory builds from) when the asked
    mode is the lane's own. A mode the lane is not in has no bundle, so the preview's own resolve stands in
    and the receipt says so (``contract_source``).
    """

    from agent_runtime.agent_readiness import persona_profile_context
    from agent_runtime.app_functions import app_functions_of_chat
    from agent_runtime.install_roots import resolve_persona_profile
    from agent_runtime.mcp import admission_strips
    from agent_runtime.chat_tools.chat_chrome import chrome_facts, shown_chat

    try:
        # In the agent's own home, as its turn runs: which web, vision or browser tool can run hangs on that
        # home's sign-ins and settings.
        with persona_profile_context(resolve_persona_profile(persona)), shown_chat(session_id), app_functions_of_chat(session_id):
            # Looked up on their modules per call, so a patched bundle or surface is the one this preview reads.
            bundle = lane_bundles.chat_lane_bundle(persona, session_id=session_id)
            if bundle.permission_mode == permission_mode:
                contract, source = bundle.tool_contract(), "chat_lane_bundle"
            else:
                contract = {
                    "enabled_toolsets": list(visibility.get("effective_toolsets") or []),
                    "blocked_tool_names": list(visibility.get("blocked_tool_names") or []),
                    "chat_lane_defer_tools": list(bundle.defer_tools),
                    "disabled_toolsets": list(bundle.disabled_toolsets),
                }
                source = "preview_mode_override"
            blocked = contract.get("blocked_tool_names") or ()
            if permission_mode == PERMISSION_MODE_READ_ONLY:  # the block its run has
                blocked = AllToolsBut(reading_tools().difference(blocked))
            admitted = sorted(getattr(bundle.admission, "server_names", ()) or ())
            receipt = tool_surface.compute_tool_surface(
                enabled_toolsets=contract.get("enabled_toolsets"),
                disabled_toolsets=contract.get("disabled_toolsets") or (),
                blocked_tool_names=blocked,
                defer_tools=contract.get("chat_lane_defer_tools") or (),
                admission_stripped_toolsets=admission_strips(
                    contract.get("enabled_toolsets"), admitted_servers=admitted
                ),
            ).receipt()
            chrome = chrome_facts(session_id) if session_id else None
    except Exception as exc:  # the preview reports a fault; it never hides the rest of the diff
        reason = type(exc).__name__
        return {**tool_surface.not_computed(reason), "unavailable": reason, "counts": {}}
    receipt["contract_source"] = source
    if chrome:
        receipt["chrome"] = chrome
    return receipt


def set_chat_permission(
    subject: str,
    persona: Any | None,
    *,
    session_id: str,
    mode: str = "",
    reason: str = "",
    expires_at: str | None = None,
    ttl_seconds: int | None = None,
    turns: int | None = None,
) -> dict[str, Any]:
    """An operator sets one chat's permission mode; the record and the chat's state after the write.

    ``persona`` is ``None`` for a profile conversation, whose state is read by ``subject``.
    ``ttl_seconds`` stands in for ``expires_at`` when that is blank."""

    expires = str(expires_at or "").strip() or None
    if expires is None and ttl_seconds is not None:  # 0 has ended, it is not for ever
        expires = (datetime.now(UTC) + timedelta(seconds=ttl_seconds)).isoformat().replace("+00:00", "Z")
    record = ChatToolPermissionStore().set(
        persona_id=subject,
        session_id=str(session_id or ""),
        mode=str(mode or "profile_default"),
        reason=str(reason or ""),
        source="operator",
        expires_at=expires,
        turns_remaining=turns,
    )
    return {
        "ok": True,
        "permission": {
            "persona_id": record.persona_id,
            "session_id": record.session_id,
            "mode": record.mode,
            "reason": record.reason,
            "source": record.source,
            "updated_at": record.updated_at,
            "expires_at": record.expires_at or None,
            "turns_remaining": record.turns_remaining,
        },
        "permission_state": (
            permission_state_for_subject(subject, session_id=record.session_id) if persona is None
            else permission_state_for_chat(persona, session_id=record.session_id)),
    }
