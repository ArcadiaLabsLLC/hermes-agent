
__layer__ = "models"

#: The wire codes a refusal answers: JSON-RPC's bad argument and failure, the fork's missing thing and conflict.
ERR_INVALID_PARAMS = -32602
ERR_HANDLER_FAILED = -32000
ERR_NOT_FOUND = 4001
ERR_CONFLICT = 4090
_FAMILY_CODES = {"invalid_params": ERR_INVALID_PARAMS, "not_found": ERR_NOT_FOUND, "conflict": ERR_CONFLICT,
                 "unavailable": ERR_HANDLER_FAILED, "handler_failed": ERR_HANDLER_FAILED}


def reason_code(reason: str) -> int:
    """A reason's wire code read off its spelling: ``invalid_*`` a bad argument (-32602), ``not_found`` or
    ``*_not_found`` a missing thing (4001), any other a conflict with stored state (4090)."""

    if reason.startswith("invalid_"):
        return ERR_INVALID_PARAMS
    return ERR_NOT_FOUND if reason == "not_found" or reason.endswith("_not_found") else ERR_CONFLICT


class Refusal(Exception):
    """A feature's typed refusal, answering one wire code everywhere: the RPC's error frame and the CLI's exit family
    both read :attr:`wire_code`. An int ``code`` or a family word ``code`` is the code; else the class's
    ``wire_codes`` row for its reason; else the reason's spelling (:func:`reason_code`)."""

    wire_codes: dict[str, int] = {}

    @property
    def reason_word(self) -> str:
        word = getattr(self, "reason", None) or getattr(self, "code", None) or type(self).__name__
        return str(getattr(word, "value", word))

    @property
    def wire_code(self) -> int:
        code = getattr(self, "code", None)
        if isinstance(code, int) and not isinstance(code, bool):
            return code
        if isinstance(code, str) and code in _FAMILY_CODES:
            return _FAMILY_CODES[code]
        word = self.reason_word
        return self.wire_codes.get(word, reason_code(word))

    def wire_data(self) -> dict:
        """``reason``, then ``detail`` and ``retryable`` when set, then the refusal's own safe data."""

        data: dict = {"reason": self.reason_word}
        for key in ("detail", "retryable"):
            if getattr(self, key, None) is not None:
                data[key] = getattr(self, key)
        for key in ("data", "details", "safe_details"):
            if isinstance(getattr(self, key, None), dict):
                data.update(getattr(self, key))
        return data


class AgentRuntimeError(Refusal):
    """Base class for agent runtime harness errors; each subclass's ``code`` is its reason word."""


class StoreCorrupt(AgentRuntimeError):
    """Raised when persisted JSON cannot be decoded into the expected model."""

    code = "store_corrupt"
    wire_codes = {"store_corrupt": ERR_HANDLER_FAILED}



# S54 removed ``LegacyOrchestratorRemoved``. S5 deleted the legacy orchestrator
# it was raised for; S41 removed the last binding that still imported the name.

class NotFound(AgentRuntimeError):
    """Raised when a persisted runtime entity cannot be found."""

    code = "not_found"


class AlreadyExists(AgentRuntimeError):
    """Raised when creating an entity that already exists."""

    code = "already_exists"


class EventPayloadTooLarge(AgentRuntimeError):
    """Raised when an event payload exceeds the Stage 1 JSONL budget."""

    code = "event_payload_too_large"
    wire_codes = {"event_payload_too_large": ERR_INVALID_PARAMS}


class StaleRevision(AgentRuntimeError):
    """Raised when an optimistic ``--expect-revision`` check fails.

    The card was mutated since the caller read it; the caller should refresh and
    replay (or surface the conflict). Replaying the same ``--idempotency-key``
    never raises this — it returns the recorded result.
    """

    code = "stale_revision"


class ArchiveUnreadable(AgentRuntimeError):
    """Raised when an actor's ARCHIVE copy exists but cannot be decoded.

    Narrower than :class:`StoreCorrupt` on purpose, because the archive copy is
    not merely data — it is where the revision guard's token LIVES between a
    remove and the re-add that follows it. ``upsert_actor`` bases the new
    revision on the archived one so a re-added key carries its history forward;
    swallowing a decode failure there made the base 0 and the new revision 1,
    silently handing every peer a token lower than the one they already hold.
    A write that cannot read the number it must bump is a fault, not a fresh
    start, and the launcher's guard is only as honest as this token.

    ``code`` rides the RPC error envelope verbatim, the same way
    :class:`WorkspaceDeleteBlocked`'s does.
    """

    code = "archive_unreadable"
    wire_codes = {"archive_unreadable": ERR_HANDLER_FAILED, "actors_unreadable": ERR_HANDLER_FAILED,
                  "persona_instances_unreadable": ERR_HANDLER_FAILED}


class ActorsUnreadable(ArchiveUnreadable):
    """Raised when a read that must see the WHOLE actor directory cannot.

    ``office_store.archived_actor_keys_for_instance`` raises it rather than
    answering from the actor ROWS alone, which drop undecodable files.

    A guard that cannot see its evidence REFUSES. Subclasses
    :class:`ArchiveUnreadable` so every translation arm that already learned the
    "a file the write depends on will not decode" condition covers this one
    without a new branch, and carries its OWN ``code`` so the operator's cure
    (repair or remove the unreadable ACTOR file, not the archive copy) is not
    mislabelled.
    """

    code = "actors_unreadable"


class ActorArchived(AgentRuntimeError):
    """Raised when an upsert would re-add an actor key that was DELETED.

    ``upsert_actor`` used to read any upsert of an archived key as operator
    intent to re-add, and acted on it: it cleared the resurrection-guard ledger
    entry AND unlinked the archive copy. Measured live on 2026-08-27 — a retire
    acked ``archived_actor_keys=[...]`` with no failures, and a launcher that
    had booted nineteen seconds earlier re-pushed the same actors as
    ``state: active, updated_by: operator``. Because the archive copy was then
    gone, the retire REPLAY could no longer find anything to report and answered
    ``already_retired: true, archived_actor_keys: []`` forever: a permanent
    wedge that only ``harness office actor-remove`` cleared.

    The intent reading was the defect. A blind re-push carries no intent at all,
    and the two are indistinguishable at the store — which is why the door now
    needs a key (``resurrect=True``) rather than being held open for whoever
    walks through it.

    NON-RETRYABLE. The cure is not "try again": the actor was deleted on the
    authority, so the client must drop its local row. Re-placing is a NEW create
    with a freshly minted id, never a resurrection of this key.
    """

    code = "actor_archived"

    def __init__(self, message: str, *, safe_details: dict | None = None):
        super().__init__(message)
        self.safe_details = dict(safe_details or {})


class PersonaInstancesUnreadable(ArchiveUnreadable):
    """Raised when a persona-lane write cannot see the WHOLE instance directory.

    The persona twin of :class:`ActorsUnreadable`, and the third subsystem to
    reach the same defect through its own guard. ``PersonaInstanceStore.list_all``
    drops a row file it cannot decode, and the arms that DECIDE on that list are
    writers: the steering repair derives ``live_ids`` from it and strips every
    child edge naming a row that is merely unreadable — a delete-shaped write
    produced by a parse error — and the backlink release promises to have
    released EVERY child reference before an owner is archived, a completeness
    claim the short list cannot support.

    A write that cannot read the rows it decides against REFUSES. Reads are
    untouched: the store still lists, and the count travels beside the rows
    (:class:`~.persona_assignments.PersonaInstanceScan`) so a projection can
    state it rather than describe a short answer as complete.
    """

    code = "persona_instances_unreadable"


class SyncConflict(AgentRuntimeError):
    """Raised when an office row is under an unresolved realm-sync conflict, or a
    conflict-resolution verb targets a row that has none."""

    code = "sync_conflict"


class ProbeIsolationViolation(AgentRuntimeError):
    """Raised when a run that demanded an isolated probe root would touch the live store.

    Guards Stage-C / QA probe runs: with ``HERMES_REQUIRE_ISOLATED_ROOT`` set, the
    resolved runtime root must be a dedicated ``agent-runtime-probe-*`` temp dir won via
    the env layer, so a probe can never persist persona instances into the live store.
    """

    reason = "probe_isolation_violation"
    wire_codes = {"probe_isolation_violation": ERR_HANDLER_FAILED}


class WorkspaceDeleteBlocked(AgentRuntimeError):
    """Raised when a workspace hard-delete is refused by a delete guard.

    ``code`` is the typed machine reason (``workspace_has_goals`` /
    ``realm_default_workspace``) and rides the CLI error envelope verbatim;
    ``safe_details`` carries operator-safe counts/hints only, never content.
    """

    def __init__(self, code: str, message: str, *, safe_details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.safe_details = dict(safe_details or {})


class WorkspaceUnresolved(AgentRuntimeError):
    """Raised when an office write would AUTHOR a surface for an unresolvable id.

    ``OfficeStore.ensure_surface`` lazily created a default surface for ANY id
    that passed ``serde.safe_id``, with no existence check at all. The measured
    consequence (2026-08-17 / EG-0.1): a leaked test context minted a whole live
    office in the operator's runtime root — one ``office.surface.created``, 67
    actor upserts and a ``revision 67`` actor file — for a workspace id no verb
    ever authorised and no ``workspace.created`` event ever named. The parity
    warning could report the wreckage afterwards; nothing refused it at the door.

    THE ACCEPTED CONSEQUENCE, stated so a field report of it is not read as a
    regression: a machine whose workspace record has not synced yet now gets a
    VISIBLE typed refusal instead of silently minting an orphan. That is the
    ruling's intent, not a side effect of it.

    Scoped to CREATION. An existing surface whose workspace record has since gone
    is still read, projected and archivable — see ``ensure_surface``'s ordering
    note. Refusing reads would break every projection of an orphan the operator
    is trying to clean up.

    Homed here beside ``WorkspaceDeleteBlocked`` / ``StaleRevision``, with the
    same ``code`` + ``safe_details`` shape, so
    CLI and RPC envelopes carry a machine reason verbatim through the mapping
    they already have. B23(v) is the recorded hazard this avoids: two exception
    vocabularies for one contract, noticed only when a third site copies the
    wrong one.
    """

    wire_codes = {"workspace_unresolved": ERR_NOT_FOUND}

    def __init__(
        self,
        message: str,
        *,
        code: str = "workspace_unresolved",
        safe_details: dict | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.safe_details = dict(safe_details or {})
