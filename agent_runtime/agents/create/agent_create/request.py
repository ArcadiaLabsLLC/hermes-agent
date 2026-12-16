"""What is being asked, and is it well-formed: ``AgentCreateRequest`` and the
one validation walk ``normalize_agent_create`` — syntax, then the roster, then
the position, then the skills, in that order — each step a named function.

The roster check is ``roster``'s, the default name ``display_name``'s and the
placement id ``placement_id``'s; this module only reads the wire's shape and
asks them in order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.agents.create.agent_create.outcome import AgentCreateInvalid, DEFAULT_AGENT_FOLDER, MAX_IDEMPOTENCY_KEY_LENGTH
from agent_runtime.agents.create.agent_create.roster import _known_persona_id
from agent_runtime.agents.create.agent_create.display_name import distinct_default_display_name
from agent_runtime.agents.create.agent_create.placement_id import _placement_id

__layer__ = "stores"

AGENT_CREATE_METHOD_PARAMS = (
    "persona_id", "workspace_id", "position", "skills", "idempotency_key",
    "placement_id", "display_name", "realm_id", "folder", "correlation_id",
    "client_scope", "source_instance_id", "request_id", "install_id",
)

#: The seat's params: an unseated create (no ``workspace_id``) sending one is
#: refused ``workspace_id_required`` rather than silently making no seat.
UNSEATED_REFUSED_PARAMS = ("position", "placement_id", "skills", "realm_id", "folder")

#: ``runtime.agent.place``'s params: create's, less ``source_instance_id`` — a
#: seat starts from its agent, never from another seat.
AGENT_PLACE_METHOD_PARAMS = tuple(
    name for name in AGENT_CREATE_METHOD_PARAMS if name not in {"source_instance_id", "request_id", "install_id"}
) + ("review",)


@dataclass(frozen=True)
class AgentCreateRequest:
    """A normalised create. Every field is already store-safe."""

    persona_id: str
    workspace_id: str
    #: ``None`` means the client did not aim — the layout policy chooses (D2).
    #: It is NOT a missing value to be defaulted somewhere later: the ONE site
    #: that resolves it is :func:`placement_position_policy`, and since H-H10 it
    #: runs INSIDE ``office_lock``, so the actor set it reads IS the set the
    #: write lands beside rather than the closest this lane could get to it.
    position: tuple[float, float] | None
    #: ``None`` means the client sent no ``skills`` key at all, and the new
    #: instance's ``skill_overrides`` stays ``None`` (inherit the persona's,
    #: live). A LIST — including an empty one — is an explicit assignment, and
    #: ``[]`` therefore means "override with nothing", which is a different
    #: agent from one that inherits. See :func:`_skills` (D5).
    skills: tuple[str, ...] | None
    idempotency_key: str
    placement_id: str
    display_name: str | None
    default_display_name: str
    realm_id: str | None
    folder: str
    correlation_id: str | None
    client_scope: str | None = None
    source_instance_id: str | None = None
    install_id: str = ""
    request_id: str | None = None
    session_id: str | None = None
    reservation_owner: str | None = None

    @property
    def seated(self) -> bool:
        """``False`` for an unseated create: no workspace, so no placement and no skills phase."""

        return bool(self.workspace_id)

    @property
    def persona_instance_id(self) -> str:
        from agent_runtime.agents.identity.persona_assignments.identity import persona_instance_id_for_placement

        return persona_instance_id_for_placement(self.placement_id)


def _position(value: Any) -> tuple[float, float] | None:
    """The operator's aim, or ``None`` when there was none (plan D2).

    ``None`` — an omitted key or an explicit JSON ``null`` — is ABSENCE, and
    absence is a legal request answered by the layout policy. It used to refuse
    ``position_invalid``, which is why ``--pos`` was required and why every door
    without a canvas had nothing to send.

    Treating explicit ``null`` as absence rather than as a malformed value is
    the deliberate half of that: a JSON client that spells "no opinion" as
    ``null`` means the same thing as one that omits the key, and refusing one
    while accepting the other would make the wire's meaning depend on a
    serializer's `omit-none` setting.

    Everything else refuses exactly as before — a one-element list, a string, a
    bool pair, an infinity — because those are an aim that did not survive
    transport, not the absence of one.
    """

    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise AgentCreateInvalid(
            "position_invalid", "invalid params: position must be [x, y]"
        )
    try:
        x = float(value[0])
        y = float(value[1])
    except (TypeError, ValueError, OverflowError) as exc:
        raise AgentCreateInvalid(
            "position_invalid", "invalid params: position must be numeric"
        ) from exc
    # ``bool`` is an ``int``: ``[True, False]`` would otherwise place an agent
    # at (1.0, 0.0) and read as a deliberate placement forever.
    if any(type(point) not in (float, int) for point in value):
        raise AgentCreateInvalid(
            "position_invalid", "invalid params: position must be numeric"
        )
    if x != x or y != y or abs(x) == float("inf") or abs(y) == float("inf"):
        raise AgentCreateInvalid(
            "position_invalid", "invalid params: position must be finite"
        )
    return (x, y)


#: The instance store's own override cap (``safe_skill_overrides`` slices to
#: 40), re-spelled as a REFUSAL rather than inherited as a silent truncation: a
#: create whose 41st skill vanished on the way to the store would report
#: ``assigned`` with 41 entries and hold 40.
MAX_SKILLS = 40


def _skills(value: Any) -> tuple[str, ...] | None:
    """The requested skill ids, or ``None`` when the client sent no opinion.

    SHAPE only. Whether an id RESOLVES — and whether its installed copy matches
    the repo's — is the skills PHASE's question, asked after the placement, and
    it must be: a refusal here refuses before any write, and D4 rules that a
    skills fault never costs an agent its placement.

    Absence and ``null`` both mean inherit, for the same reason
    :func:`_position` reads them as one: a client spelling "no opinion" as
    ``null`` means what one omitting the key means, and the wire's meaning must
    not depend on a serializer's omit-none setting. An empty LIST is not
    absence — it is an explicit "no skills", recorded as ``[]``.

    Every member is a stripped string; blanks are dropped and duplicates
    collapse to their first appearance, which is the store's own
    ``safe_skill_overrides`` behaviour re-spelled so the ack's ``assigned``
    list is the list that was written rather than a superset of it.
    """

    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        raise AgentCreateInvalid(
            "skills_invalid", "invalid params: skills must be a list of skill ids"
        )
    ids: list[str] = []
    for item in value:
        if not isinstance(item, str):
            # A dict/list/None member is a client that built the wrong payload,
            # not a skill nobody has: refusing it here is honest, and letting it
            # through as ``str(item)`` would place an agent and then refuse the
            # skills phase on an id spelled ``{'id': 'x'}``.
            raise AgentCreateInvalid(
                "skills_invalid",
                "invalid params: every skills entry must be a skill id string",
            )
        text = str(item).strip()
        if not text or text in ids:
            continue
        ids.append(text)
    if len(ids) > MAX_SKILLS:
        raise AgentCreateInvalid(
            "skills_invalid",
            f"invalid params: skills must name {MAX_SKILLS} ids or fewer",
        )
    return tuple(ids)


def _workspace_id(params: dict[str, Any], *, seat_optional: bool) -> str:
    """The seat's workspace, or ``""`` for an unseated create that sends none of the seat's params."""

    workspace_raw = params.get("workspace_id")
    workspace_id = workspace_raw.strip() if isinstance(workspace_raw, str) else ""
    if workspace_id:
        return workspace_id
    # The same reason string the office legs spend, on purpose: one client
    # branch covers "the launcher forgot the workspace" on every method.
    # An unseated create sends none of the seat's params; one that does
    # meant a seat and forgot where.
    # MUTATION: drop ``not seat_optional or`` and
    # test_a_place_with_no_workspace_is_still_refused reddens.
    if not seat_optional or workspace_raw is not None or any(
        params.get(name) is not None for name in UNSEATED_REFUSED_PARAMS
    ):
        raise AgentCreateInvalid(
            "workspace_id_required",
            "invalid params: workspace_id must be a non-empty string",
        )
    return ""


def _idempotency_key(value: Any) -> str:
    """The create's retry key: a non-blank string no longer than the receipt store holds."""

    idempotency_key = value.strip() if isinstance(value, str) else ""
    if not idempotency_key:
        raise AgentCreateInvalid(
            "idempotency_key_required",
            "invalid params: idempotency_key must be a non-empty string",
        )
    if len(idempotency_key) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise AgentCreateInvalid(
            "idempotency_key_invalid",
            "invalid params: idempotency_key must be "
            f"{MAX_IDEMPOTENCY_KEY_LENGTH} characters or fewer",
        )
    return idempotency_key


def _optional_token(value: Any) -> str | None:
    """A sent token, store-safe, or ``None`` when absent or blank."""

    return safe_assignment_token(value) or None if value is not None else None


def _optional_text(value: Any, *, limit: int) -> str | None:
    """A sent free-text field, store-safe, or ``None`` when absent or blank."""

    return safe_assignment_text(value, limit=limit) or None if value is not None else None


def _client_scope(params: dict[str, Any]) -> str | None:
    """The conversation owner the request names, or ``invalid_client_scope``."""

    from agent_runtime.chats import ConversationOwnerError, request_client_scope

    try:
        return request_client_scope(params)
    except ConversationOwnerError as exc:
        raise AgentCreateInvalid("invalid_client_scope", "Invalid conversation owner.") from exc


def normalize_agent_create(
    params: dict[str, Any], *, persona: Any | None = None, seat_optional: bool = False
) -> AgentCreateRequest:
    """Validate + normalise one create request. Raises :class:`AgentCreateInvalid`.

    Runs BEFORE any store is touched, so a refusal here provably wrote nothing.
    That property is why the roster check (UC-H2) belongs here and not in the
    store: until this returns, the create has left no roster row, no chat root,
    no placement and no reservation receipt to clean up.

    ``seat_optional`` is the create's (not the place's): with no ``workspace_id``
    the request makes an UNSEATED agent (``workspace_id`` and ``placement_id``
    are ``""``), and the seat's own params — ``position``, ``placement_id``,
    ``skills`` — are refused ``workspace_id_required``, the reason a client
    already reads for "this needs a workspace" (row
    ``RT-ONE-CREATE-VERB-MAKES-AN-AGENT-WITH-OR-WITHOUT-A-WORKSPACE``).

    The steps run in the order the refusals must win: persona, workspace,
    position, skills, idempotency key, placement id, client scope, then the
    free fields.
    """

    persona_id = _known_persona_id(params.get("persona_id"), persona)
    if persona_id != params.get("persona_id"):
        raise AgentCreateInvalid("invalid_params", "persona_id must be an exact identifier.")
    if not seat_optional and {"request_id", "source_instance_id", "install_id"}.intersection(params):
        raise AgentCreateInvalid("invalid_params", "Placement requires an existing persona and idempotency_key.")
    workspace_id = _workspace_id(params, seat_optional=seat_optional)
    position = _position(params.get("position"))
    skills = _skills(params.get("skills"))
    uses_request = "request_id" in params
    if uses_request and "idempotency_key" in params:
        raise AgentCreateInvalid("invalid_params", "Provide exactly one supported retry key.")
    idempotency_key = _idempotency_key(params.get("request_id" if uses_request else "idempotency_key"))
    if uses_request and params["request_id"] != idempotency_key:
        raise AgentCreateInvalid("invalid_params", "request_id may not contain surrounding whitespace.")
    if uses_request and not params.get("install_id"):
        raise AgentCreateInvalid("invalid_params", "request_id requires install_id.")
    for name in ("realm_id", "source_instance_id"):
        value = params.get(name)
        if value is not None and (not isinstance(value, str) or not value or value != safe_assignment_token(value)):
            raise AgentCreateInvalid("invalid_params", f"Invalid {name}.")
    placement_id = _placement_id(params.get("placement_id"), persona_id, workspace_id, idempotency_key)
    client_scope = _client_scope(params)
    return AgentCreateRequest(
        persona_id=persona_id,
        workspace_id=workspace_id,
        position=position,
        skills=skills,
        idempotency_key=idempotency_key,
        request_id=idempotency_key if uses_request else None,
        placement_id=placement_id,
        display_name=safe_assignment_text(params.get("display_name"), limit=120) or None,
        default_display_name=distinct_default_display_name(persona_id, persona),
        realm_id=_optional_token(params.get("realm_id")),
        folder=safe_assignment_text(params.get("folder"), limit=80) or DEFAULT_AGENT_FOLDER,
        correlation_id=_optional_text(params.get("correlation_id"), limit=200),
        client_scope=client_scope,
        source_instance_id=safe_assignment_token(params.get("source_instance_id")) or None,
    )
