"""Read children through the exact operator conversation and its recorded DB."""

from agent_runtime.upstream_doors import conversation_messages, session_record_row
from persistence.conversation.messages import ConversationRequest
import json
from pathlib import Path
from dataclasses import dataclass

from agent_runtime.install_roots import roots
from agent_runtime.upstream_doors import agent_session_store, session_store, session_store_path
from agent_runtime.runtime_config import load_agent_runtime_config
from agent_runtime.chats import OperatorConversationRefused
from agent_runtime.chats import operator_session_read, inspection_identity
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.install_roots import resolve_persona_profile
from agent_runtime.agents.profiles.profile_context import persona_profile_context
from agent_runtime.agents.subagents.model import HISTORY_OPERATIONS, SETTINGS_OPERATIONS, SPAWNING_OPERATIONS, Refusal, SubagentError, public_capabilities, validate_request
from agent_runtime.agents.subagents.native import inspect_records, registry_snapshot
from agent_runtime.agents.subagents.references import references

__layer__ = "lanes"


def _belongs(record, db, session_id, home):
    """Use the actual child's captured home and DB, never ambient profile state."""
    agent = record.get("agent")
    db_path = session_store_path(agent_session_store(agent))
    logs_dir = getattr(agent, "logs_dir", None)
    durable_owner = record.get("owner_agent_session_id")
    if (record.get("owner_session_record") is not None or not db_path or
            not logs_dir or not durable_owner):
        return False
    if Path(db_path).resolve() != Path(session_store_path(db)).resolve() or Path(logs_dir).resolve().parent != home:
        return False
    lineage = session_store(db).lineage
    requested_tip = lineage.resolve_resume_target(session_id)
    if not requested_tip:
        return False
    # A sub-agent's own sub-agent is owned by the SUB-AGENT's session (RT-SUBAGENT-ROSTER-OMITS-HELPERS-HELPER: one
    # ran four minutes and was never listed). Climb the delegation edge the sub-agent's session recorded —
    # ``model_config._delegate_from``, the one edge upstream follows out of an execution transcript
    # (``gateway/run_notifications_ownership.py``) and ``history_store.owned_history_sessions`` already reads —
    # until a session resolves to this conversation's tip. A branch or a reset carries no such edge.
    # MUTATION: return after the first hop and test_subagent_operator_descendants reddens (the nested sub-agent
    # is not listed).
    seen = set()
    for _hop in range(_MAX_DELEGATE_HOPS + 1):
        # Resolve only ids that actually exist in this owner's database. Unknown
        # identities cannot become authority through a best-effort resolver fallback.
        row = session_record_row(db, durable_owner) if durable_owner not in seen else None
        if row is None:
            return False
        seen.add(durable_owner)
        if lineage.resolve_resume_target(durable_owner) == requested_tip:
            return True
        durable_owner = _delegated_from(row)
        if not durable_owner:
            return False
    return False


#: How far a sub-agent's lineage is climbed to its conversation. Real nesting is ``delegation.max_spawn_depth``
#: (default 2); this only stops a corrupt chain from costing an unbounded run of session reads.
_MAX_DELEGATE_HOPS = 8


def _delegated_from(row) -> str:
    """The session that delegated to ``row``'s session (``model_config._delegate_from``), else ``""``."""
    config = row.get("model_config")
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except ValueError:
            return ""
    source = config.get("_delegate_from") if isinstance(config, dict) else None
    return source if isinstance(source, str) else ""


def _subagent_profile_binding(instance):
    # The instance's persona from this feature's own roster; the console's inspection reads the same
    # roster, and the agent code never reaches up into the console for it.
    persona = next((row for row in ensure_persisted_personas(load_agent_runtime_config())
                    if row.id == instance.persona_id), None)
    if persona is None:
        raise OperatorConversationRefused("agent_unavailable")
    binding = resolve_persona_profile(persona)
    if binding.readiness != "ready":
        raise OperatorConversationRefused("profile_unavailable")
    return binding


@dataclass
class _Owner:
    params: dict
    instance_id: str
    db: object
    home: Path

    def visible(self, record):
        return _belongs(record, self.db, self.params["session_id"], self.home)

    # A child stays addressable (``child_ref``) and controllable for its conversation's lifetime
    # (RT-SUBAGENTS-ASYNC-CHILD-NO-REF): authority is the durable lineage ``_belongs`` proves — the
    # child's own SessionDB and profile home, and its ``owner_agent_session_id`` resolving to this
    # conversation's tip — the same spine upstream's own ``delegate_task`` list/steer/stop falls back
    # to when the parent object is gone. Requiring a LIVE parent turn hid an async child whose
    # spawning turn had ended: no turn live meant no control, and a later turn's agent is never its
    # ancestor, so the child read ``child_ref: null``.
    def exact(self, record):
        return self.visible(record)

    controllable = exact

    def revalidate(self):
        with operator_session_read(self.params) as (instance, session):
            binding = _subagent_profile_binding(instance)
            if ((binding.profile_home or session.scope.head_home).resolve() != self.home or
                    Path(session_store_path(session.db)).resolve() != Path(session_store_path(self.db)).resolve()):
                raise SubagentError(Refusal.WRONG_OWNER)


def _operator_owner(params, instance, session):
    """(binding, home, identity, owner) of the exact operator conversation's children."""
    binding = _subagent_profile_binding(instance)
    # An inherited profile is pinned to the conversation's recorded head,
    # not whichever profile a different turn temporarily exports to os.environ.
    home = (binding.profile_home or session.scope.head_home).resolve()
    identity = inspection_identity(params, session.owner)
    owner = (tuple(sorted(identity.items())), str(home), str(Path(session_store_path(session.db)).resolve()))
    return binding, home, identity, owner


def inspect_operator(operation: str, params: dict) -> dict:
    with operator_session_read(params) as (instance, session):
        binding, home, identity, owner = _operator_owner(params, instance, session)

        if operation in SETTINGS_OPERATIONS:
            from agent_runtime.agents.subagents.settings import inspect_settings
            return {**identity, **inspect_settings(operation, params, owner=owner, home=home)}
        if operation in SPAWNING_OPERATIONS:
            # Operator turns run delegate_task in the serve itself: the pause is serve-wide.
            from agent_runtime.agents.subagents.spawning import inspect_spawning
            validate_request(operation, params)
            generation = references.require_generation(owner, params.get("expected_generation"))
            return {**identity, **inspect_spawning(operation, params, generation=generation,
                                                   host_kind="operator_runtime")}
        checked = _Owner(params, instance.id, session.db, home)
        if operation in HISTORY_OPERATIONS:
            from agent_runtime.agents.subagents.history import inspect_history
            data = inspect_history(operation, params, owner=owner, db=session.db,
                                   session_id=params["session_id"], home=home, revalidate=checked.revalidate)
            return {**identity, **data}
        with persona_profile_context(binding, runtime_root=roots.store_root()):
            records = [record for record in registry_snapshot() if checked.visible(record)]
            data = inspect_records(operation, params, owner=owner, visible=records,
                                   exact=checked.exact, revalidate=checked.revalidate, controllable=checked.controllable)
        return {**identity, **public_capabilities(operation, data)}


def inspect_operator_child_skills(operation: str, params: dict) -> dict:
    """``runtime.operator.conversation.skills`` on the child ``child_ref`` names (RT-SERVE-SKILLS-OPERATOR-CHILD-ADDRESS).

    The ``child_ref`` is the one ``runtime.operator.conversation.subagents.list`` minted for this exact
    conversation, so the same owner derivation resolves it here; a replaced or foreign child is
    ``subagent_reference_stale``, never the parent's catalog. ``list`` / ``detail`` / ``history`` read the
    child's own working directory, tools and session; ``lend`` (``skills``, ``mode: lend | revoke``,
    ``request_id``) writes the child's lend and steers it, the worker lane's ``eternia.skills.lend`` in-serve.
    """
    from agent_runtime.skills import skill_load_history
    from agent_runtime.skills import SkillInspectionError
    from agent_runtime.chats import (
        child_reader_scope, lend_announcement, lend_request, read_skills, record_lend,
    )
    from agent_runtime.agents.subagents.commands import control_records
    from agent_runtime.agents.subagents.native import _named_child, still_registered

    child_ref = params.get("child_ref")
    if not isinstance(child_ref, str) or not child_ref or len(child_ref) > 512:
        raise SubagentError(Refusal.INVALID)
    try:
        lend = lend_request(params) if operation == "lend" else None
    except ValueError as exc:
        raise OperatorConversationRefused("invalid_lend_request") from exc
    with operator_session_read(params) as (instance, session):
        binding, home, identity, owner = _operator_owner(params, instance, session)
        checked = _Owner(params, instance.id, session.db, home)
        with persona_profile_context(binding, runtime_root=roots.store_root()):
            records = [record for record in registry_snapshot()
                       if checked.visible(record) and still_registered(record)]
            child = _named_child(owner, records, checked.exact, child_ref)
            if lend is None:
                cwd, can_load, key = child_reader_scope(child, session.row.get("cwd"))

                def history() -> dict:
                    # A live child is running: its history is never complete.
                    messages = (
                        conversation_messages(session.db, key, ConversationRequest(include_lineage=True))
                        if key
                        else []
                    )
                    return {"loaded": skill_load_history(messages), "historyComplete": False}

                try:
                    data = read_skills(operation, cwd=cwd, can_load=can_load, skill_id=params.get("skill_id"),
                                       history=history, child=child)
                except SkillInspectionError:
                    raise
                except ValueError as exc:
                    raise OperatorConversationRefused("invalid_skill_id") from exc
                checked.revalidate()
                return {**identity, "child_ref": child_ref, **data}
            skills, mode, request_id = lend
            try:
                target, lent = record_lend(child, skills, mode, owner_session=params["session_id"])
            except OSError as exc:
                raise SubagentError(Refusal.UNKNOWN) from exc
        try:
            steer = control_records("steer", {"child_ref": child_ref, "request_id": f"lend:{request_id}",
                                              "text": lend_announcement(mode, skills)},
                                    owner=owner, records=records, exact=checked.exact, revalidate=checked.revalidate)
        except SubagentError:  # the lend is written; only the announcement did not reach the child
            steer = {}
        return {**identity, "child_ref": child_ref, "target": target, "skills_lent": list(lent),
                "effective": "next_turn", "steered": steer.get("status") == "queued"}
