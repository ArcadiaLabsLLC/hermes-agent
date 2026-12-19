"""Who may be created: the persona roster, its accepted spellings, and the
roster check every create door asks before any write (UC-H2).

The roster read is STRICT (:func:`persona_roster` raises a typed fault) and the
display lookup is FORGIVING (:func:`resolve_persona` answers ``None``); the
check routes through the strict half so an unreadable config is never refused
as the operator's bad id.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from agent_runtime.agents.identity.persona_assignments.identity import _normalize_instance_source_persona
from agent_runtime.agents.identity.personas import profile_persona_resolution
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.vocabulary import safe_assignment_token
from agent_runtime.agents.create.agent_create.outcome import AgentCreateInvalid, PERSONA_NOT_FOUND_REASON, PERSONA_ROSTER_UNAVAILABLE_REASON, PersonaRosterUnavailable, persona_roster_unavailable_message

__layer__ = "stores"

#: How many placeable ids the refusal spells out before it stops and points at
#: the verb. A bound, not a preference: this string is an ERROR message on a
#: lane whose envelopes are read by a launcher panel, and a runtime with a
#: hundred personas must not turn a one-line refusal into a page. The live
#: operator root carries five, so the cap is dormant there and the list is
#: whole; it exists for the root that is not this one.
PERSONA_CHOICE_LIST_LIMIT = 20

_PROFILE_PREFIX = "profile_"


def persona_roster() -> list[Any]:
    """Every persisted persona, or raise :class:`PersonaRosterUnavailable`.

    The STRICT half of the lookup. An EMPTY list is a real answer — a runtime
    that genuinely has no personas — and is distinct from a raise. That
    distinction matters more than it looks: UC-0 measured a hermetic root's
    default roster as empty, so "no personas" is a reachable state, not an
    impossible one, and a create against it should be refused rather than
    excused.
    """

    try:
        from agent_runtime.store import load_agent_runtime_config
        from agent_runtime.agents.identity.roster import ensure_persisted_personas

        return list(ensure_persisted_personas(load_agent_runtime_config()))
    except Exception as exc:  # re-raised as a typed fault below
        raise PersonaRosterUnavailable(str(exc)) from exc


def _roster_ids_for(persona_id: Any) -> tuple[str, str]:
    """The two spellings a roster row may match: the exact id, then its safe token."""

    raw = str(persona_id or "").strip()
    return raw, safe_assignment_token(raw)


def _stored_persona(personas: Sequence[Any], persona_id: Any) -> Any | None:
    """The stored persona *persona_id* names among *personas*, or ``None``.

    Exact id, then its safe-token spelling; a ``profile_<name>`` id no row carries names the one stored
    persona that owns profile ``name``, and nothing when no persona or two own it. Never a persona built
    here: profile discovery stores a ``profile_<name>`` row for each profile no persona owns.
    """
    raw, token = _roster_ids_for(persona_id)
    for wanted in (raw, token):
        found = next((persona for persona in personas if getattr(persona, "id", None) == wanted), None)
        if found is not None:
            return found
    if not raw.lower().startswith(_PROFILE_PREFIX):
        return None
    profile_id = safe_assignment_token(raw[len(_PROFILE_PREFIX):])
    # MUTATION: answer an in-memory persona for an unowned ``profile_<token>`` here and, with the same
    # mutation in identity/actions._agent_action_subject (the place's second guard),
    # test_a_profile_id_no_stored_persona_holds_is_refused_before_any_write reddens.
    return profile_persona_resolution(profile_id, list(personas))[0] if profile_id else None


def persona_by_id(cfg, persona_id: str):
    """The stored persona *persona_id* names (:func:`_stored_persona`), or ``None``."""
    # ensure_persisted_personas returns the seeded base profile plus the dormant
    # resolvable catalog, so typed pipeline ids resolve.
    return _stored_persona(list(ensure_persisted_personas(cfg)), persona_id)


def resolve_persona(persona_id: str) -> Any | None:
    """The persisted persona for *persona_id*, or ``None``.

    Deliberately narrow: exact id, then the safe-token spelling. Never
    raises: a config this process cannot load is "no persona", and the caller's
    fallback covers it.
    """

    try:
        personas = persona_roster()
    except PersonaRosterUnavailable:
        return None
    for wanted in _roster_ids_for(persona_id):
        for persona in personas:
            if getattr(persona, "id", None) == wanted:
                return persona
    return None


def accepted_persona_spellings(persona: Any, roster: Sequence[Any]) -> list[str]:
    """Every spelling ``--persona`` accepts for *persona*, bare id first.

    The ONE authority for the question "how may an operator name this row",
    shared by :func:`persona_not_found_message`'s choice list and by the
    ``harness agent list`` row. Two spellings at most, and the second is
    CONDITIONAL on something the id alone cannot show.

    A stored ID resolves first. Otherwise ``profile_<token>`` names the profile's
    one owner (:func:`persona_by_id`), so it is advertised only when the profile
    has exactly one.
    """

    persona_id = str(getattr(persona, "id", "") or "").strip()
    spellings = [persona_id] if persona_id else []
    profile = str(getattr(persona, "hermes_profile", "") or "").strip()
    if not profile:
        return spellings
    owners = [
        str(getattr(row, "id", "") or "").strip()
        for row in roster
        if str(getattr(row, "hermes_profile", "") or "").strip() == profile
    ]
    profile_spelling = f"{_PROFILE_PREFIX}{profile}"
    if owners == [persona_id] and profile_spelling not in spellings:
        spellings.append(profile_spelling)
    return spellings


def _choice_entry(spellings: list[str]) -> str:
    """One choice as the refusal lists it: ``id`` or ``id (or profile_x)``."""

    return spellings[0] + (f" (or {spellings[1]})" if len(spellings) > 1 else "")


def _placeable_persona_choice_text() -> str:
    """The refusal's choice list, or ``""`` when there is nothing to offer.

    Best-effort ON PURPOSE. It is reached only after a refusal has already been
    decided, so a roster this second read cannot open must degrade the message
    back to its cure sentence rather than convert a refusal the caller can act
    on into a fault it cannot — the exact collapse
    :class:`PersonaRosterUnavailable` exists to prevent, one layer out.
    """

    try:
        roster = list(persona_roster())
    except PersonaRosterUnavailable:
        return ""
    spelled = (accepted_persona_spellings(persona, roster) for persona in roster)
    listed = [_choice_entry(spellings) for spellings in spelled if spellings]
    if not listed:
        return ""
    shown = listed[:PERSONA_CHOICE_LIST_LIMIT]
    remainder = len(listed) - len(shown)
    return "; ".join(shown) + (f"; and {remainder} more" if remainder else "")


def persona_not_found_message(persona_id: Any) -> str:
    """The ONE spelling of the refusal, shared by every lane (UC-H2/UC-H4).

    It names the cure, because the operator who hits this has usually typed a
    plausible-looking id (``qa_agent`` for ``qa``) and has no way to know the
    roster from the error alone.

    Since 2026-09-02 it also names the CHOICES. Naming the verb was the whole
    cure while the operator was at a console with a shell; it is not one for a
    script, a cron or a remote ``call`` leg, none of which can run a second
    command to find out what the first would have accepted. Both accepted
    spellings ride along for the same reason ``--persona`` takes two: ``qa``
    and ``profile_launcher-qa`` are the same agent, and nothing else in the
    CLI says so.
    """

    base = (
        f"unknown persona: {str(persona_id or '')!r} is not in the agent roster; "
        "run `harness agent list` to see the personas that exist, or add it "
        "before creating an instance for it"
    )
    choices = _placeable_persona_choice_text()
    return f"{base}. Placeable now: {choices}" if choices else base


def _persona_is_unknown(persona_id: str, persona: Any | None = None) -> bool:
    """Does this create name a persona that does not exist?

    One rule for every id, ``profile_<token>`` included: only a stored persona is placed
    (profile discovery stores the row for a profile no persona owns).

    ``persona`` is the caller's already-resolved persona object, from
    :func:`persona_by_id`, which answers stored rows only, so "the caller found one"
    settles the question without a second lookup; without one, the roster is asked the
    same question (:func:`_stored_persona`).

    Asks :func:`persona_roster` rather than :func:`resolve_persona`, and the
    difference is the whole point. ``resolve_persona`` answers ``None`` for BOTH
    "no such persona" and "this process could not read the config" — correct for
    its original job (a display-name fallback, where either miss is harmless)
    and WRONG here, where the answer decides whether a durable write is refused.
    Routed through the forgiving lookup, an unreadable config would refuse every
    bare-id create on every lane with a message blaming the operator's id.

    So this raises :class:`PersonaRosterUnavailable` instead of returning
    ``True``. A fault the caller cannot act on must not wear the costume of a
    refusal the caller can.
    """

    if persona is not None:
        return False
    return _stored_persona(persona_roster(), persona_id) is None  # raises PersonaRosterUnavailable


def require_known_persona(
    persona_id: str, persona: Any | None = None
) -> dict[str, Any] | None:
    """The argv lanes' shape of the same refusal, or ``None`` to proceed.

    The unified lane raises :class:`AgentCreateInvalid` from
    ``normalize_agent_create``; the legacy ``persona instance`` verbs print
    an ``{"ok": false, …}`` payload and exit 2. Same predicate, same message —
    one spelling, two envelopes.
    """

    try:
        unknown = _persona_is_unknown(persona_id, persona)
    except PersonaRosterUnavailable as exc:
        return {
            "ok": False,
            "error": persona_roster_unavailable_message(exc),
            "reason": PERSONA_ROSTER_UNAVAILABLE_REASON,
            "persona_id": persona_id,
            "next_expected": (
                "run `harness doctor` to find why the agent roster cannot be "
                "read, then re-run — the persona id is not the problem"
            ),
        }
    if not unknown:
        return None
    return {
        "ok": False,
        "error": persona_not_found_message(persona_id),
        "reason": PERSONA_NOT_FOUND_REASON,
        "persona_id": persona_id,
        "next_expected": (
            "run `harness agent list` to see the personas that exist, then "
            "re-run with one of them"
        ),
    }


def _usable_persona_spelling(persona_raw: Any) -> bool:
    """Is *persona_raw* a non-blank string whose token survives the tokenizer?

    ``_normalize_instance_source_persona`` COLLAPSES an unusable id to the
    literal token ``persona`` rather than refusing, which is right for the send
    path (it must never drop a turn) and wrong for a create: it would mint a
    durable roster row and a placement for an agent class nobody asked for. So
    the collapse is detected before it happens, on the same tokenizer.
    """

    if not isinstance(persona_raw, str) or not persona_raw.strip():
        return False
    stripped = persona_raw.strip()
    body = persona_raw[len(_PROFILE_PREFIX):] if stripped.lower().startswith(_PROFILE_PREFIX) else persona_raw
    return bool(safe_assignment_token(body))


def _known_persona_id(persona_raw: Any, persona: Any | None) -> str:
    """The create's persona id: a usable token naming a persona the roster holds (UC-H2), or a refusal.

    Syntax first, roster second, and in that order deliberately: an unusable id
    is a client bug with its own reason string, and re-labelling it
    ``persona_not_found`` would send the launcher's decoder down the wrong
    branch. The roster read is the FIRST question the create asks of the world,
    asked before any store is touched rather than in the store
    (``add_instance`` is also the restore/rebind chokepoint, and refusing there
    would need an audit of every historical row's persona id).
    """

    if not _usable_persona_spelling(persona_raw):
        raise AgentCreateInvalid(
            "persona_id_required",
            "invalid params: persona_id must be a non-empty string",
        )
    persona_id = _normalize_instance_source_persona(persona_raw)
    try:
        persona_unknown = _persona_is_unknown(persona_id, persona)
    except PersonaRosterUnavailable as exc:
        # A fault, not a bad id — and it keeps its own reason all the way to the
        # client so a decoder can tell "fix your id" from "fix your runtime".
        raise AgentCreateInvalid(
            PERSONA_ROSTER_UNAVAILABLE_REASON,
            persona_roster_unavailable_message(exc),
        ) from exc
    if persona_unknown:
        raise AgentCreateInvalid(
            PERSONA_NOT_FOUND_REASON, persona_not_found_message(persona_id)
        )
    return persona_id
