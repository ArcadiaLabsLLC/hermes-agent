"""The agent records: a persona, an instance of it (with its id shape and model overrides) and an assignment."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any

from agent_runtime.vocabulary.states import WorkerSessionState

__layer__ = "models"


#: A field's PREVIOUS spelling → the spelling this edition stores and publishes. Read at the pull door
#: and the store decoder, never written (plan
#: ``docs/agent-runtime-harness/planned/recall-field-rename-mixed-editions-2026-11-06.md``): S1 read the
#: then-next spelling ``recall_shared_workspaces`` as ``recall_shared_projects``; S3
#: (``RT-WS-RECALL-RENAME-S3-PUBLISH``) flipped it, so this edition publishes the workspace name and
#: still reads a Project edition's body, and a row a Project edition stored, as the same fact.
PERSONA_INSTANCE_KEY_ALIASES: dict[str, str] = {"recall_shared_projects": "recall_shared_workspaces"}


def stored_instance_body(raw: Any) -> Any:
    """A stored instance row read into FIELD names, whichever edition wrote it.

    An S1-or-older edition stored ``recall_shared_projects``; S2 and later write
    ``recall_shared_workspaces``. A row carrying both (never written by either) keeps the field's own
    spelling. A non-mapping is returned as is."""

    if not isinstance(raw, dict) or not any(key in raw for key in PERSONA_INSTANCE_KEY_ALIASES):
        return raw
    body = dict(raw)
    for key, field_name in PERSONA_INSTANCE_KEY_ALIASES.items():
        if key in body:
            value = body.pop(key)
            body.setdefault(field_name, value)
    return body


# The structural prefix every persona-instance id carries. Defined at this low
# layer (no import back into persona_assignments, which would be a cycle) so the
# PersonaInstance backfill can recognize instance-shaped tokens. The id authority
# in ``persona_assignments`` re-exports this constant + predicate; do not fork a
# second copy.
PERSONA_INSTANCE_ID_PREFIX = "personainst_"


def looks_like_persona_instance_id(token: object) -> bool:
    """True when ``token`` is structurally a persona-instance id (``personainst_*``).

    The steering-parent SET (``steered_by``) may hold ONLY these. A non-instance
    principal — the operator, a bare persona/role token — is never a steering
    parent. Read projections filter on this predicate so a legacy row that
    already carries such a value renders as an accounted anomaly, never as a
    phantom "steered by <principal>" edge.
    """
    return isinstance(token, str) and token.strip().startswith(PERSONA_INSTANCE_ID_PREFIX)


#: The one prefix of a profile persona's id (``profile_<name>``): the persona a Hermes profile stands for,
#: found by discovery rather than authored. Its own channel ``personainst_profile_<name>`` is the one
#: channel still opened on a persona's id (``InstanceKind.PROFILE_CHANNEL``).
PROFILE_PERSONA_PREFIX = "profile_"


def is_profile_persona(persona_id: object) -> bool:
    """True when ``persona_id`` names a profile persona (``profile_<name>``)."""
    return isinstance(persona_id, str) and persona_id.startswith(PROFILE_PERSONA_PREFIX)


class InstanceMode(StrEnum):
    """What an instance row's ``mode`` says it is doing. The row keeps ``mode`` a ``str`` (a typed field would
    refuse rows written with a retired mode); :func:`holds_chat` is the one reading of it."""

    CONFIGURED = "configured"
    CHAT = "chat"


def holds_chat(instance: object) -> bool:
    """True when the row holds an open chat: its mode is ``chat``. Every other stored mode, a retired one
    included, reads as not holding a chat."""
    return str(getattr(instance, "mode", "") or "").lower() == InstanceMode.CHAT


def session_belongs_to_chat_lane(session_id: str, *, handle: str, default_session: str | None) -> bool:
    """True when ``session_id`` is the target instance's chat lane.

    Tight by design (this is 'review OUR thread', not a transcript browser): the
    target instance's current default pointer, or a session minted for exactly
    that instance — ``persona_chat_<handle>_<12 hex>`` (see
    ``persona_chat_session_id_for``). The trailing segment MUST be a bare 12-hex
    suffix so a sibling's session (``persona_chat_<handle>_agent_2_<hex>``) is not
    swallowed by the primary's prefix: ``personainst_qa`` must not match
    ``personainst_qa_agent_2``'s session. Anything else — another teammate's or
    sibling's chat, a task/worker session — is foreign and refused. A word of the
    chat id's shape, read by the console's operator chat and by agent chat alike.
    """
    from agent_runtime.vocabulary.serde import is_hex

    if default_session and session_id == default_session:
        return True
    if not handle:
        return False
    prefix = f"persona_chat_{handle}_"
    if not session_id.startswith(prefix):
        return False
    tail = session_id[len(prefix):]
    return is_hex(tail.lower(), 12)


#: THE deliberate-placement discriminator, mirrored byte-for-byte from the
#: launcher's ``_deliberatePlacementSuffix``
#: (``mission_agent_identity.dart:121``). Both repos must answer the same
#: question the same way about the same id: hermes derives the instance id from
#: the placement id (``persona_instance_id_for_placement`` — prefix + token),
#: and the launcher then asks THIS pattern of the derived id to decide whether
#: the row is a deliberate placement or a conversational channel. An id that
#: clears one side and not the other is the wrong-alice incident of 2026-08-27:
#: a hand-typed ``--placement-id known_alice`` minted
#: ``personainst_known_alice``, which the launcher read as conversational,
#: folded into the operator-channel dedupe, and — newer-wins — evicted the
#: operator's own ``personainst_profile_alice`` from the roster.
#:
#: The ``_agent_`` marker is the load-bearing half, not the tail: a bare hex
#: tail would make any persona token ending in eight hex characters read as a
#: deliberate placement forever. Two tails are legal because two mints are
#: live — ``_agent_<hex8>`` is current, ``_agent_<n>`` is the legacy counter
#: still carried by rows that predate it.
DELIBERATE_PLACEMENT_SUFFIX = re.compile(r"_agent_(\d+|[0-9a-f]{8})$")


def looks_like_deliberate_placement(token: object) -> bool:
    """True when ``token`` ends in the deliberate-placement shape.

    Asked of a PLACEMENT id, not an instance id, because the tail survives the
    derivation unchanged (the prefix is prepended, the token is not rewritten),
    so fencing the input fences the derived id too.
    """
    return isinstance(token, str) and bool(DELIBERATE_PLACEMENT_SUFFIX.search(token.strip()))


#: The refusal a caller-supplied placement id earns when it would derive an
#: instance id neither repo's discriminator can classify. Spelled once and
#: spent by all three placement doors (``agent create`` and the two
#: ``persona instance`` verbs) so the operator reads one sentence whichever
#: door they knocked on.
PLACEMENT_ID_NOT_DISCRIMINABLE_REASON = "placement_id_not_discriminable"


def placement_id_not_discriminable_message(placement_id: str) -> str:
    """Name BOTH cures, because both are legitimate and they are not equivalent.

    Omitting the flag is right for a caller that only wants an agent placed;
    supplying the shape is right for a caller that is PREDICTING the actor key
    from the id it sent. Canonicalizing silently would serve the first and
    strand the second, which is why this refuses instead of rewriting.
    """
    return (
        f"invalid params: placement_id {placement_id!r} is not a deliberate-placement id "
        "— omit --placement-id to have one minted, or supply the "
        "<persona-token>_agent_<hex8> shape"
    )


# DC-RUNTIME-INSTANCES-DIR-RESIDUE removed ``GoalRuntimeInstance``: its store lost every writer at
# S53 and its last reader with RT-WRITERLESS-GOAL-LANE-READ-RESIDUE.


#: Stored autonomy spellings outside the enum. ``review`` was the field's old
#: default and always meant ``propose_only``; ``apply_with_review`` was a member
#: that no workflow read (``coordinator_permissions.scope_for_persona`` granted it
#: the autonomous scope), deleted 2026-10-18 (RT-AUTONOMY-APPLY-WITH-REVIEW).
_AUTONOMY_ALIASES: dict[str, str] = {"review": "propose_only", "apply_with_review": "autonomous"}


class AutonomyLevel(StrEnum):
    PROPOSE_ONLY = "propose_only"
    AUTONOMOUS = "autonomous"

    @classmethod
    def _missing_(cls, value: object) -> AutonomyLevel | None:
        if not isinstance(value, str):
            return None
        key = value.strip().lower()
        key = _AUTONOMY_ALIASES.get(key, key)
        return next((member for member in cls if member.value == key), None)


@dataclass(slots=True)
class AgentPersona:
    id: str
    display_name: str
    role: str
    # ``model`` / ``provider`` / ``api_mode`` / ``model_override_issued_at`` were deleted
    # 2026-12-20: an agent's model is held once, by its Hermes profile (``<profile
    # home>/config.yaml`` ``model.{default, provider, api_mode}``, owner ruling 2026-12-20).
    # Rows that still carry the keys load without them (``serde`` drops unknown keys).
    # ``toolsets`` was deleted 2026-10-08 (tool-visibility split, slice 1): the
    # persona-level list admitted nothing since S0a A1 — the bound profile's
    # ``toolsets:`` is the one declaration (``persona_profiles.declared_lane_toolsets``).
    # Store rows that still carry the key load without it (``serde`` drops
    # unknown keys); the key stays on disk, read by nothing.
    # ``system_prompt_path`` and ``soul_overlay_path`` were deleted 2026-12-19: an
    # agent's prompt is held once, by its Hermes profile (``<profile home>/SOUL.md``).
    # Rows that still carry the keys load without them (``serde`` drops unknown keys).
    autonomy: AutonomyLevel = AutonomyLevel.PROPOSE_ONLY
    hermes_profile: str | None = None
    skills: list[str] = field(default_factory=list)
    required_mcp_servers: list[str] = field(default_factory=list)
    include_profile_memory: bool = False
    include_core_context_files: bool = False
    repo_scope: str | None = None
    repo_scope_label: str | None = None
    iteration_budget: int | None = None
    max_wall_seconds: float | None = None
    max_api_calls: int | None = None
    max_total_tokens: int | None = None
    readiness: dict[str, Any] = field(default_factory=dict)
    # issued_at of the last applied template SKILLS write (`harness persona
    # set-skills`). The agent's model write keeps its own clock beside the model,
    # in the profile's config.yaml (``providers.default_model``).
    skills_override_issued_at: datetime | None = None
    schema_version: int = 1
    # Existing persona authority owns the inherited character default.
    character_assignment: dict[str, Any] | None = None
    # Shipped agents (``agent_runtime.agents.create.bundled_agents``, owner 2026-11-19): ``"eternia"``
    # on a record that REFERENCES an agent the build ships — its definition is read
    # from the build on every load, so an update reaches it with no store write.
    origin: str | None = None
    # The shipped version a reference was last written under; a local edit made
    # under an older version is reset by the update.
    bundled_version: str | None = None
    # ``{"id", "name"}`` of the agent this one was duplicated from.
    based_on: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        # Every constructor and ``replace`` path lands on the enum, aliases included.
        self.autonomy = AutonomyLevel(self.autonomy)


# S56 deleted the ``WorkerSession`` dataclass with
# ``agent_runtime/worker_sessions.py``. Nothing constructs, reads or persists a
# worker row any more; ``WorkerSessionState`` survives because
# ``PersonaInstance.state`` is typed on it.


#: ``PersonaInstance.chat_head_kind`` values (chat-head-per-profile plan §7.2
#: decision 1). ``None`` on a record reads as the process kind.
CHAT_HEAD_KIND_PROCESS = "process"


CHAT_HEAD_KIND_PER_PROFILE = "per_profile"


@dataclass(slots=True)
class PersonaInstance:
    id: str
    persona_id: str
    role: str
    display_name: str
    # No ``profile_id``: an instance's profile is its persona's ``hermes_profile``, held
    # once, so a persona rebind moves every placement at once. Rows still carrying the
    # retired key load without it (``serde._coerce`` ignores unknown keys).
    runtime_root: str
    state: WorkerSessionState
    mode: str = "configured"
    goal_id: str | None = None
    # Scope-provenance pointers: the Mission Control realm/workspace this
    # instance belongs to, stamped at placement creation from the operator
    # client's active scope (a deliberate placement is minted INSIDE one
    # workspace's scene). None = runtime-global — canonical seeded rows and
    # pre-pointer records. These are the instance's own "belongs to" claim;
    # read-side consumers resolve the ids against the live realm/workspace
    # stores and fall back to roster/goal joins, so a stale pointer degrades
    # honestly instead of inventing scope.
    realm_id: str | None = None
    workspace_id: str | None = None
    # PROVENANCE: who caused this instance to exist — the asking agent instance or
    # ``"operator"`` — written once at creation (``agent_create``'s mint,
    # ``_maybe_stamp_spawned_by``). Never a steering edge and never on the agent
    # row's wire; it answers a coordinator's ownership and spawn budget.
    spawned_by: str | None = None
    # THE parent set (Stage 77 multi-parent fan-in): the persona-instance ids that
    # steer this child. Empty = standalone owner. A creator that is an agent
    # instance is written here at creation as its first parent.
    steered_by: list[str] = field(default_factory=list)
    returned_to: str | None = None
    current_chat_goal: str | None = None
    skill_overrides: list[str] | None = None
    # Instance-level model override tier: None = inherit the agent's profile
    # live (cascade: chat-session override > instance > profile config > root default).
    model: str | None = None
    provider: str | None = None
    api_mode: str | None = None
    # Per-instance reasoning-effort override (None = inherit the runtime default;
    # applies only for models that support reasoning effort). One of
    # hermes_constants.VALID_REASONING_EFFORTS or "none". Rides the same
    # model-override lane as model/provider/api_mode so a set-model write can
    # move all four together and use_profile_default clears them together.
    reasoning_effort: str | None = None
    # issued_at of the last applied model write; stale writes are superseded.
    model_override_issued_at: datetime | None = None
    current_assignment_id: str | None = None
    current_task_id: str | None = None
    active_run_id: str | None = None
    # Durable pointer to the operator-owned Mission Control chat root.  This is
    # deliberately independent from worker/run sessions: a task bind may come
    # and go without changing which operator conversation opens by default.
    default_chat_session_id: str | None = None
    # WHERE ``default_chat_session_id`` dereferences: the chat head home whose
    # ``state.db`` holds this instance's operator transcript, stamped by
    # ``PersonaInstanceStore.open_chat`` whenever the bind resolved an
    # AUTHORITATIVE chat scope — at creation, and re-affirmed on every turn
    # (the send path re-enters ``open_chat`` per turn). This is the
    # ``INSTANCE_RECORDED`` rung of
    # ``chat_session_scope.resolve_chat_session_scope``: the chat head is a
    # PER-CONVERSATION fact (different personas legitimately live in different
    # profile DBs), so no machine-level pointer can answer it alone.
    # ``None`` = UNRECORDED, deliberately distinct from a mismatch: a row that
    # predates the stamp, or one whose every bind so far ran under a degraded
    # ambient scope, falls through to the shared-root pointer exactly as
    # before. NOT projected onto the snapshot/patch wire (the wire rows are
    # explicit allowlists); persisted rows carrying it are safe under older
    # code because ``serde._coerce`` ignores unknown keys.
    chat_head_home: str | None = None
    # WHICH derivation stamped ``chat_head_home`` (chat-head-per-profile plan
    # §7.2 decision 1): ``CHAT_HEAD_KIND_PROCESS`` — the process head
    # (``HERMES_HEAD_HOME`` / pointer), every row on disk before the plan — or
    # ``CHAT_HEAD_KIND_PER_PROFILE`` — the instance's own agent profile home,
    # which outranks the env head for this conversation. ``None`` reads as
    # ``process``. Like ``chat_head_home``, it projects to no wire field.
    chat_head_kind: str | None = None
    # RT-PERSONA-ENSURE-REVERTS-INSTANCE-RENAME: True once the operator named this
    # instance (``update_profile(display_name=...)``, the launcher's Edit profile).
    # ``PersonaInstanceStore.ensure_for_persona`` synced the persona's own name onto
    # the hidden copy only while this was False; the sync left with the mint
    # (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT), and the flag stays a record
    # of the operator's rename. Local-only: an older member's pull door refuses unknown keys.
    display_name_custom: bool = False
    # Persistent local privacy stamp (ISO date), including profile channels. Independent of
    # placement, never replicated. The agents door owns the sharing decision.
    adopted_from_global: str | None = None
    # Repo slots (build plan §3.3, OWNER 2026-10-04): the subset of this
    # instance's workspace's declared slots it works in — the AUTHORITY the
    # launcher's Agent Console edits. Empty means NONE (never "all"); a slot may
    # sit in several instances' lists at once. Each assigned slot bound here
    # loads its CLAUDE.md + AGENTS.md into the turn. ``primary_slot`` is the
    # default working directory (None = the first assigned, reported as such);
    # ``slots_issued_at`` orders writes so a stale whole-row copy cannot revert
    # a newer assignment. All three travel with the persona-instance family.
    assigned_slots: list[str] = field(default_factory=list)
    primary_slot: str | None = None
    slots_issued_at: datetime | None = None
    # RT-PROJECT-CHAT-RECALL-ACROSS-STORES: this agent's recall also searches the
    # shared chat store of its own workspace (when that workspace shares its chats).
    # Off by default; ``runtime.persona.instance.recall.set`` edits it on
    # the slot lane's clock (``slots_issued_at``). Memory extraction never reads it.
    # RT-WS-RECALL-RENAME-S2-FIELD / -S3-PUBLISH: the workspace name, stored and published; a Project
    # edition's ``recall_shared_projects`` is read as it (``PERSONA_INSTANCE_KEY_ALIASES``).
    recall_shared_workspaces: bool = False
    # RT-SLOT-CONTEXT-FILE-PICKS: a per-slot override of which context files load,
    # keyed by assigned slot key. ``slot_context_files[slot]`` is the subset of
    # ``CLAUDE.md`` / ``AGENTS.md`` the agent switched ON for that slot (an empty
    # list loads neither); a slot ABSENT from it keeps today's ruling (the
    # declaration's ``context.files``, else the one-file default). It is a choice
    # about the agent and travels. ``slot_context_custom[slot]`` is THIS machine's
    # one picked ``.md`` (an absolute path), honoured only under an override; it
    # never travels — a local path is each machine's own, like a slot's fill. Both
    # ride the slot lane's clock (``slots_issued_at``).
    slot_context_files: dict[str, list[str]] = field(default_factory=dict)
    slot_context_custom: dict[str, str] = field(default_factory=dict)
    # S70 (contract 54) removed ``context_receipt_id`` / ``compression_receipt_id``
    # / ``tool_budget_used`` / ``watchdog_warning_count`` from this record. Their
    # only writers died with the worker/goal lanes; ``ensure_for_personas`` (since
    # removed) was left resetting values nothing could set. ``token_budget_used`` and
    # ``last_heartbeat_at`` are equally writer-less but STAY: both still have live
    # readers (the Launcher's token-total fallback and its roster-recency /
    # gateway-frame lanes; the orphan classifier's heartbeat hold went 2026-12-20), so retiring
    # them is a reader-side decision, not a wire cleanup. Dropping a field here is
    # safe against persisted rows: ``serde._coerce`` builds kwargs from the
    # dataclass fields and silently ignores unknown keys already on disk.
    skill_manifest_hash: str | None = None
    token_budget_used: int = 0
    last_heartbeat_at: datetime | None = None
    updated_at: datetime | None = None
    schema_version: int = 1
    # None retains legacy assignment until the acknowledged migration. A v1
    # record distinguishes inherit / explicitly unassigned / assigned.
    character_assignment: dict[str, Any] | None = None

    def record_creator(self, creator: str) -> None:
        """Stamp who caused this instance to exist; a creator that is an agent instance also
        becomes its first steering parent when it has none yet."""

        self.spawned_by = creator
        if not self.steered_by and looks_like_persona_instance_id(creator):
            self.steered_by = [creator]


def apply_instance_model_overrides(
    persona: AgentPersona, instance: PersonaInstance | None
) -> AgentPersona:
    """Overlay an instance's skill overrides onto its backing persona.

    Pure: returns a copy, never mutates. ``None`` on the instance means inherit
    the persona's skills live. The instance's MODEL tier is not folded here: a
    persona holds no model (its profile does), and every turn reads the
    instance's model, provider and api_mode off the instance itself
    (``chats.next_turn_model_selection``).
    """

    instance_skills = getattr(instance, "skill_overrides", None) if instance is not None else None
    if instance_skills is None:
        return persona
    return replace(persona, skills=list(instance_skills))


@dataclass(slots=True)
class PersonaAssignment:
    id: str
    persona_instance_id: str
    persona_id: str
    kind: str
    state: str
    title: str
    message: str
    created_by: str
    created_at: datetime
    updated_at: datetime
    task_id: str | None = None
    goal_id: str | None = None
    stage_id: str | None = None
    operation_id: str | None = None
    repo_bundle_id: str | None = None
    repo: str | None = None
    affected_paths: list[str] = field(default_factory=list)
    proof_targets: list[str] = field(default_factory=list)
    acceptance: list[str] = field(default_factory=list)
    non_goals: list[str] = field(default_factory=list)
    allowed_decisions: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    run_ids: list[str] = field(default_factory=list)
    proof_ids: list[str] = field(default_factory=list)
    context_receipt_ids: list[str] = field(default_factory=list)
    evidence_kind: str = "task_bound"
    production_proof_eligible: bool = True
    archive_scope: str = "task"
    client_message_id: str | None = None
    last_error: str | None = None
    completed_at: datetime | None = None
    signal_hash: str | None = None
    schema_version: int = 1


# Synthetic operator-channel personas built from a raw Hermes profile carry the
# "profile" role sentinel (see ``agent_runtime.agents.persona_by_id``). They are not
# a typed mission slot, so it is not a real ``AgentRole`` — passing it straight into
# ``AgentRole(...)`` raises ``'profile' is not a valid AgentRole`` and kills the whole
# operator chat turn. Unknown roles remain data and ``validate_toolsets`` applies
# no role-specific ceiling.
PROFILE_ROLE_SENTINEL = "profile"

#: Historical persona-id spellings, BOTH directions: a key persisted under one
#: spelling is also consulted (never substituted) under the other. The one
#: owner of the ``alice_supervisor`` <-> ``neko_supervisor`` alias.
_PERSONA_ID_ALIASES: dict[str, tuple[str, ...]] = {
    "alice_supervisor": ("neko_supervisor",),
    "neko_supervisor": ("alice_supervisor",),
}


def persona_id_aliases(persona_id: str) -> tuple[str, ...]:
    """The OTHER spellings ``persona_id`` is also known by (``()`` for most ids)."""

    return _PERSONA_ID_ALIASES.get(str(persona_id or "").strip(), ())
