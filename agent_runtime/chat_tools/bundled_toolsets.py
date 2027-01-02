"""Which toolsets a person switched on or off for an agent: the record, its verbs, and the bundled edition's own refusal.

A toolset switched off stays off in every chat of the agent, whichever edition runs. Asking the person a question cannot
be switched off.

Owner ruling 2026-10-21 (row RT-NAMESPACE-SHARED-CONFIG-SHELL-FAMILY): the bundled edition subtracts
its profile's ``toolsets.disabled`` at load time whatever the shared namespace ``config.yaml`` says; a
single agent opts back in only through an explicit approval record the bundled edition writes.
Plan: ``docs/agent-runtime-harness/archive/bundled-shell-family-opt-in-2026-10-21.md``.

:func:`bundled_disabled_toolsets` is what the chat lane's request carries as ``disabled_toolsets``.
Upstream unions config's own ``agent.disabled_toolsets`` INTO the request's list, so a config can add a
disable but never remove one the request carries. The Developer Edition answers what a person switched off.

The record is ``<persona's bound profile home>/approvals/toolsets.json`` — in the profile home the
bundled edition owns, never the shared namespace config the Developer Edition may write; the Developer Edition writes
its ``switched_off`` rows there too, never an approval. It is read at request-build time, cached by file mtime, so a grant takes effect on the next turn. The list itself is
``agent_runtime.install_roots.withheld_toolsets``, which every agent build subtracts too.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Iterable, Sequence
from datetime import datetime, UTC
from enum import StrEnum
from pathlib import Path
from typing import Any

from agent_runtime.install_roots import installed_profile
from agent_runtime.install_roots import DESKTOP_PROFILE
from agent_runtime.install_roots import (
    ALWAYS_ON, TOOLSET_RECORD_PARTS, TOOLSET_RECORD_VERSION, installed_toolset_profile, no_platform, read_approvals,
    read_switched_off, toolsets_withheld_from, withheld_by_the_install)

__layer__ = "stores"  # it writes the approval record

logger = logging.getLogger(__name__)

REASON_MAX = 240
_WRITE_WAITS_S = 10.0


class Reason(StrEnum):
    TOOLSET_ALWAYS_ON = "toolset_always_on"
    TOOLSET_NOT_THE_AGENTS = "toolset_not_the_agents"
    TOOLSET_NO_PLATFORM = "toolset_no_platform"
    TOOLSET_NOT_SHIPPED = "toolset_not_shipped"


class Mode(StrEnum):
    GRANT = "grant"
    REVOKE = "revoke"


class ToolsetApprovalRefused(ValueError):
    def __init__(self, reason: Reason, toolset: str = "") -> None:
        super().__init__(f"{reason.value}: {toolset}" if toolset else reason.value)
        self.reason = reason
        self.toolset = toolset


def edition_bundled() -> bool:
    """The build stamp's answer (``installed_profile.edition_bundled``), never a config value."""
    return installed_profile.edition_bundled()


def profile_name() -> str:
    return installed_profile.installed_profile_name()


def bundled_profile():
    return installed_toolset_profile()


def _toolset_ships(toolset: str) -> bool:
    """True when a tool of ``toolset`` can run here: an unshipped module registers none, and one whose program does not
    ship (the browser harness) registers a tool that is never offered, so granting it would change nothing."""
    from tools.registry import discover_builtin_tools, registry

    discover_builtin_tools()
    return registry.is_toolset_available(toolset)


def refusal(toolset: str, profile: Any, *, check_shipped: bool = True) -> Reason | None:
    """Why ``toolset``, which ``profile`` holds back, may not be opted into, or ``None``."""
    if no_platform(toolset, profile):
        return Reason.TOOLSET_NO_PLATFORM
    if check_shipped and not _toolset_ships(toolset):
        return Reason.TOOLSET_NOT_SHIPPED
    return None


def persona_home(persona: Any) -> Path:
    """The persona's bound profile home; a persona bound to no profile uses the active home."""
    from hermes_constants import get_hermes_home

    from agent_runtime.install_roots import resolve_persona_profile

    return resolve_persona_profile(persona).profile_home or get_hermes_home()


def personas_sharing_switches(persona: Any) -> list[Any]:
    """*persona* and every other one bound to its profile: the record is the profile's, so a switch holds for all."""
    from agent_runtime.agents import AgentStore

    home = persona_home(persona)
    return [persona, *(other for other in AgentStore().list_all()
                       if other.id != persona.id and persona_home(other) == home)]


def bundled_disabled_toolsets(persona: Any) -> tuple[str, ...]:
    """The request's ``disabled_toolsets``: what a person switched off for the persona, and the bundled profile's list
    minus its opt-ins. ``memory`` is in it while the persona's profile memory is off: upstream reads the saved notes for
    whoever is offered that toolset, so the tool goes with the notes. That entry is worked out at each read, never
    recorded, and is gone once profile memory is on."""
    withheld = toolsets_withheld_from(persona_home(persona))
    # MUTATION: leave it out and test_an_agent_with_memory_off_is_offered_no_memory_tool's list does not name it.
    if getattr(persona, "include_profile_memory", False) or "memory" in withheld:
        return withheld
    return (*withheld, "memory")


def write_approval(home: Path, toolset: str | Sequence[str], *, mode: Mode | str, reason: str = "",
                   granted_by: str = "operator") -> dict:
    """Switch ``toolset``, one or several together, on or off in ``home``'s record; returns the record.

    ``revoke`` switches it off on every edition; ``grant`` takes that back and, on the bundled edition, opts the agent
    into a toolset this install holds back. All of them are written or none, and nothing when they stand as asked.
    ``granted_by`` is a field so a confirmed self-request can be added later without a schema bump; this cut writes
    ``operator`` only (the plan's open ruling on who may grant)."""
    mode, bundled = Mode(mode), edition_bundled()
    names = dict.fromkeys([toolset] if isinstance(toolset, str) else toolset)
    held = {name for name in names if bundled and name in bundled_profile().disabled_toolsets}
    for name in names:
        if mode is Mode.REVOKE and name in ALWAYS_ON:
            raise ToolsetApprovalRefused(Reason.TOOLSET_ALWAYS_ON, name)
        if mode is Mode.GRANT and name in held and (why := refusal(name, bundled_profile())) is not None:
            raise ToolsetApprovalRefused(why, name)
    from utils import atomic_json_write

    from agent_runtime.build_identity import build_stamp
    from agent_runtime.vocabulary import hold_file_lock

    def stamped(name):
        return {"toolset": name, "granted_at": datetime.now(UTC).isoformat(), "granted_by": granted_by,
                "edition": "bundled" if bundled else "developer", "build": build_stamp().commit or "",
                "reason": str(reason or "")[:REASON_MAX]}

    path = Path(home).joinpath(*TOOLSET_RECORD_PARTS)
    path.parent.mkdir(parents=True, exist_ok=True)
    with hold_file_lock(path.with_suffix(".lock"), timeout_seconds=_WRITE_WAITS_S):  # two switches at once both land
        approvals, off = list(read_approvals(home)), list(read_switched_off(home))
        # Each list ends with the rows it is to hold of these toolsets: the ones there now stay as they are.
        allowed = held if mode is Mode.GRANT else set()
        if bundled:  # what the bundled edition was granted is its own
            approvals = _rows_with(approvals, names, allowed, stamped)
        off = _rows_with(off, names, names if mode is Mode.REVOKE else (), stamped)
        record = {"schema_version": TOOLSET_RECORD_VERSION, "approvals": approvals, "switched_off": off}
        if (tuple(approvals), tuple(off)) != (read_approvals(home), read_switched_off(home)):
            atomic_json_write(path, record)
    return record


def _rows_with(rows: list[dict], names: Iterable[str], wanted: Collection[str], stamped: Callable[[str], dict]) -> list[dict]:
    """*rows* where, of *names*, exactly the *wanted* have one."""
    there = {row["toolset"] for row in rows}
    return [row for row in rows if row["toolset"] not in names or row["toolset"] in wanted] + [
        stamped(name) for name in names if name in wanted and name not in there]


#: The approve verb's modes, for a caller checking its input.
APPROVAL_MODES = tuple(Mode)


def approve_persona_toolset(persona: Any, toolset: str | Sequence[str], *, mode: Mode | str, reason: str = "") -> dict:
    """An operator switches one of ``persona``'s toolsets on or off, or several together; the answer the approve verb
    sends.

    A typed refusal (:class:`Reason`) is ``{"ok": False, "reason": ..., "toolset": ...}``, with the toolset it is about,
    and nothing is written; otherwise each toolset's row after the write, a single one's also spread in the answer."""
    home, single = persona_home(persona), isinstance(toolset, str)
    names, before = [toolset] if single else list(dict.fromkeys(toolset)), toolsets_withheld_from(home)
    try:
        has = _switchable(persona, home)
        if stranger := next((name for name in names if name not in has), None):
            raise ToolsetApprovalRefused(Reason.TOOLSET_NOT_THE_AGENTS, stranger)
        write_approval(home, names, mode=mode, reason=reason, granted_by="operator")
    except ToolsetApprovalRefused as refused:
        return {"ok": False, "reason": refused.reason.value, "toolset": refused.toolset}
    if toolsets_withheld_from(home) != before:
        logging.getLogger(__name__).info("persona.toolset_approved persona_id=%s toolsets=%s mode=%s",
                                         persona.id, ",".join(names), Mode(mode).value)
        from agent_runtime.store import EventLog, emit_store_event

        for one in personas_sharing_switches(persona):
            # MUTATION: leave it out and test_a_group_is_switched_whole_and_told_once hears nothing.
            emit_store_event(EventLog(), "persona.updated",
                             {"persona_id": one.id, "display_name": getattr(one, "display_name", None)}, domain="store")
    rows = [_toolset_row(home, name) for name in names]
    return {"persona_id": persona.id, "mode": Mode(mode).value, **(rows[0] if single else {}), "toolsets": rows}


def _toolset_row(home: Path, toolset: str) -> dict:
    """``on``: whether the agent has it; ``tools``: their names. ``off_by``: ``person`` or ``install`` when it does not. ``locked``: why its
    switch does nothing here, if it does nothing."""
    from agent_runtime.chat_tools.tool_names import tool_names_for_toolsets

    off = toolset in {str(row["toolset"]) for row in read_switched_off(home)}
    held = toolset in withheld_by_the_install(home)
    locked = Reason.TOOLSET_ALWAYS_ON if toolset in ALWAYS_ON else None
    if edition_bundled() and toolset in bundled_profile().disabled_toolsets:
        locked = refusal(toolset, bundled_profile())
    return {"toolset": toolset, "on": not off and not held, "granted": not off and not held,
            "off_by": "person" if off else "install" if held else None, "locked": locked.value if locked else None,
            "tools": tool_names_for_toolsets([toolset], blocked_tool_names=[])}


def _switchable(persona: Any, home: Path) -> list[str]:
    """The toolsets the persona has, those this edition holds back, and those already switched off for it."""
    from agent_runtime.chat_tools.chat_lane_scope import chat_toolsets

    held_back = bundled_profile().disabled_toolsets if edition_bundled() else ()
    return list(dict.fromkeys([*chat_toolsets(persona), *held_back,
                               *(str(row["toolset"]) for row in read_switched_off(home))]))


def persona_toolset_offers(persona: Any) -> dict:
    """Every toolset ``persona`` has, on or off, and those this edition holds back until a person allows them (the list
    verb's answer). One this install can never offer it is left out."""
    home = persona_home(persona)
    rows = [_toolset_row(home, name) for name in _switchable(persona, home)]
    return {"persona_id": persona.id,
            "toolsets": [row for row in rows if row["locked"] in (None, Reason.TOOLSET_ALWAYS_ON.value)]}


def refuse_unknown_profile_toolsets(manifest) -> None:
    """Fail loud on a bundle profile's ``toolsets.disabled`` name no toolset has (the packager's check).

    ``manifest`` is an install-roots ``ProfileManifest``; raises its ``ProfileManifestError``."""
    from agent_runtime.install_roots import ProfileManifestError

    from agent_runtime.chat_tools.toolset_names import known_toolset_names

    unknown = sorted(set(manifest.disabled_toolsets) - known_toolset_names())
    if unknown:
        raise ProfileManifestError(f"unknown toolsets in toolsets.disabled: {unknown}")
