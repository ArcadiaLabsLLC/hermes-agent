"""What a new seat is called when the client names none: the honest default
display name, and the seat numbering (``Neko Mission Lead · 2``) across the
agent's placed instances.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from agent_runtime.vocabulary import display_name_for_profile, _normalize_instance_source_persona
from agent_runtime.vocabulary import safe_assignment_text
from agent_runtime.agents.create.agent_create.roster import persona_roster, resolve_persona

__layer__ = "stores"

#: A trailing instance number — ``" · 2"``, or the retired ``" (2)"`` a seat
#: placed before 2026-11-19 still wears — stripped before counting so a re-run
#: never yields ``"Neko Mission Lead · 2 · 2"``.
_INSTANCE_NUMBER_TAIL = re.compile(r"\s*(?:·\s*(\d+)|\((\d+)\))$")
#: The separator an extra instance's number wears (owner 2026-11-19, row
#: ``RT-EXTRA-AGENT-INSTANCES-ARE-NUMBERED-WITH-A-DOT``).
INSTANCE_NUMBER_SEPARATOR = " · "


def _configured_display_name(persona: Any | None) -> str:
    """The persona's own configured ``display_name``, store-safe, or ``""``."""

    if persona is None:
        return ""
    return safe_assignment_text(getattr(persona, "display_name", None), limit=120)


def honest_default_display_name(persona_id: str, persona: Any | None = None) -> str:
    """The name a create falls back to when the client sends none.

    The persona's configured ``display_name`` first ("QA Agent"), and only then
    the title-cased id. NEVER the store template's own fallback, which is the
    bare title-cased persona id and reads to an operator as a different agent.

    ``persona`` is optional so the CLI can pass the persona object it already
    resolved through its own richer ``persona_by_id`` (preserving that lane's
    behaviour byte-for-byte) while the RPC lane, which has no such object, is
    answered by the importable lookup. The lookup is a SUBSET of the CLI
    resolver, never a superset, so the two can only ever agree.
    """

    return (
        _configured_display_name(persona)
        or _configured_display_name(resolve_persona(persona_id))
        or display_name_for_profile(str(persona_id or ""))
    )


def agent_template_rows() -> list[dict[str, str]]:
    """The templates a create accepts, each ``{id, name}`` under its honest default name: every agent, then every
    profile no agent runs on, last so a dialog never opens on one.

    The same persisted persona catalog that validates a create; raises ``PersonaRosterUnavailable`` when
    it cannot be read.
    """

    from agent_runtime.agents.profiles.profile_persona_discovery import unowned_profile_agents

    return [{"id": persona.id, "name": honest_default_display_name(persona.id, persona)}
            for persona in [*persona_roster(), *unowned_profile_agents()]]


def _worn_number(name: Any, root: str) -> int | None:
    """The instance number *name* wears for *root* (1 for the bare name), or ``None``."""

    text = str(name or "").strip()
    if not text:
        return None
    if text.lower() == root.lower():
        return 1
    match = _INSTANCE_NUMBER_TAIL.search(text)
    if match and text[: match.start()].strip().lower() == root.lower():
        return int(match.group(1) or match.group(2))
    return None


def numbered_instance_name(base: str, existing: Sequence[str]) -> str:
    """THE seat-naming rule: ``base`` when no instance wears it, else
    ``base · 2``, ``base · 3`` — the first number no instance wears.

    ``existing`` is the names the agent's other instances wear. Case-insensitive;
    a number in ``base`` itself, or a legacy ``base (2)``, is read as the same
    count, so a retry never doubles the suffix.
    """

    trimmed = (base or "").strip()
    if not trimmed:
        return ""
    root = _INSTANCE_NUMBER_TAIL.sub("", trimmed).strip() or trimmed
    worn = {number for number in (_worn_number(name, root) for name in existing) if number is not None}
    if 1 not in worn:
        return root
    number = 2
    while number in worn:
        number += 1
    return f"{root}{INSTANCE_NUMBER_SEPARATOR}{number}"


def placed_instance_display_names(persona_id: str, *, excluding_instance_id: str | None = None) -> list[str]:
    """The names every placed instance of ``persona_id`` wears, in EVERY
    workspace (owner 2026-11-19: "Per agent, everywhere").

    An instance is placed when it carries a ``workspace_id``; the agent's
    canonical roster row carries none and is not a seat, so the first placement
    keeps the plain name. ``excluding_instance_id`` leaves out the seat being
    written, so a retry keeps its own number. An unreadable store counts nothing.
    """

    from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore

    persona = _normalize_instance_source_persona(persona_id)
    try:
        instances = PersonaInstanceStore().list_all()
    except Exception:
        return []
    return [
        instance.display_name
        for instance in instances
        if instance.persona_id == persona
        and instance.id != excluding_instance_id
        and instance.workspace_id
        and instance.display_name
    ]


def placed_seat_display_name(display_name: str | None, persona_id: str, instance_id: str) -> str | None:
    """The name a PLACED seat wears for an explicit ``display_name``: kept verbatim
    when no other placed seat of the agent (any workspace) wears it, else numbered
    by :func:`numbered_instance_name` (``Neko Mission Lead · 2``).

    Row Eternia ``MC-OLD-PLACEMENT-PATH-NAMES-A-SECOND-SEAT-WITH-PARENTHESES``
    (owner 2026-11-19: "numbered per agent across every workspace"; the runtime
    owns instance names). The seat being written (``instance_id``) is not counted, so a
    retry keeps its number; an unreadable store numbers nothing.
    """

    name = safe_assignment_text(display_name, limit=120)
    if not name:
        return display_name
    others = placed_instance_display_names(persona_id, excluding_instance_id=instance_id)
    # A name no other seat wears is the caller's own and is kept verbatim (a new
    # agent's name, a deliberate seat label); only a clash is numbered.
    key = " ".join(name.split()).casefold()
    if all(" ".join(other.split()).casefold() != key for other in others):
        return name
    return numbered_instance_name(name, others) or name


def distinct_default_display_name(persona_id: str, persona: Any | None) -> str:
    """The seat label a PLACE with no ``display_name`` gets: the honest default,
    numbered across the agent's placed instances ("Neko Mission Lead · 2"). A
    create never uses it — it names a new agent, and one with no name is refused
    ``agent_name_required`` (review w1118a.41 D8)."""

    base = honest_default_display_name(persona_id, persona)
    return numbered_instance_name(base, placed_instance_display_names(persona_id)) or base
