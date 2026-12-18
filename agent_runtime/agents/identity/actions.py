"""Agent Identity offers, their exact targets and their write-side checks.

One inventory per read. A write obtains fresh authority, never a caller's
offer. The response projection stays out of frame and model serializers.
"""
from __future__ import annotations

import logging
from collections import Counter
from enum import StrEnum
from typing import Any

from agent_runtime.agents.create.agent_copy_delete import AgentDeleteRefused, DeleteInventory, _delete_plan
from agent_runtime.agents.identity.impact import RealmImpact, unknown_impact
from agent_runtime.agents.identity.persona_assignments.store import PersonaInstanceStore
from agent_runtime.agents.identity.roster import ensure_persisted_personas
from agent_runtime.agents.identity.roster_reach import profile_missing
from agent_runtime.agents.identity.targets import ExactInstances, TargetRefused, install_id, target_for
from agent_runtime.agents.locations import agent_path
from agent_runtime.agents.profiles.profile_context import resolve_persona_profile
from agent_runtime.chat_tools import SERVICE_DEFAULT_CALLER, authorize_call
from agent_runtime.chats import current_chat_principal, readable_chat_ids
from agent_runtime.store import RealmStore, WorkspaceStore, load_agent_runtime_config, persona_records_from_config
from agent_runtime.vocabulary import (
    AgentPersona, CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, PersonaInstance, TIER_CONSOLE, safe_assignment_token,
)

__layer__ = "lanes"
__all__ = ["action_inventory", "agent_action_facts", "authorize_action_ids", "authorize_agent_action",
           "enrich_agent_read", "project_agent_read"]
_LOG = logging.getLogger(__name__)


class _Action(StrEnum):
    EDIT = "edit"
    COPY = "copy"
    DELETE = "delete"
    PLACE = "place"
    OPEN = "open_console"


_METHOD = {
    _Action.EDIT: "runtime.agent.edit.preview",
    _Action.COPY: "runtime.agent.create",
    _Action.DELETE: "runtime.agent.delete",
    _Action.PLACE: "runtime.agent.place",
    _Action.OPEN: "runtime.persona.instance.open_chat",
}


def _action_offer(reason: str | None, target: dict | None = None, requires: str = "none") -> dict:
    return {"allowed": reason is None, "reason": reason, "target": target, "requires": requires}


def _unavailable(reason: str) -> dict:
    return {"actions": {key.value: _action_offer(reason) for key in _Action}, "impact": unknown_impact()}


def _principal_refusal(action: _Action, caller: Any, client_scope: str | None) -> str | None:
    permission = authorize_call(TIER_CONSOLE, caller, method=_METHOD[action])
    if not permission.ok:
        return permission.reason
    principal = current_chat_principal()
    if principal is not None:
        principal.require_live()
        if principal.client_scope and client_scope != principal.client_scope:
            return "scope_denied"
    return None


def _profile_reason(persona: AgentPersona, instance: PersonaInstance | None) -> str | None:
    if instance is not None:
        if instance.persona_id != persona.id:
            return "target_mismatch"
        if instance.profile_id and persona.hermes_profile and instance.profile_id != persona.hermes_profile:
            return "target_mismatch"
        if profile_missing(instance):
            return "profile_missing"
    binding = resolve_persona_profile(persona)
    if binding.readiness != "ready":
        return "profile_missing"
    return None


def _agent_action_subject(persona_id: str, roster: dict[str, AgentPersona]) -> tuple[AgentPersona | None, str | None]:
    """An exact persona wins. Only a unique template owner may supply a persona target."""
    if persona_id in roster:
        return roster[persona_id], None
    if not isinstance(persona_id, str) or not persona_id.startswith("profile_"):
        return None, "persona_not_found"
    name = persona_id.removeprefix("profile_")
    if not name or safe_assignment_token(name) != name:
        return None, "persona_not_found"
    owners = [p for p in roster.values() if p.hermes_profile == name]
    if len(owners) > 1:
        return None, "ambiguous_profile_persona"
    if owners:
        return owners[0], None
    return AgentPersona(persona_id, name, "profile", None, None, None, hermes_profile=name), None


def _chat_reason(instance: PersonaInstance | None, readable: frozenset[str]) -> str | None:
    if instance is None:
        return "instance_required"
    if not instance.default_chat_session_id:
        return "chat_unavailable"
    if instance.default_chat_session_id not in readable:
        return "scope_denied"
    return None


def _deletion_reason(persona: AgentPersona, inventory: DeleteInventory | None) -> str | None:
    try:
        _delete_plan(persona.id, inventory)
    except AgentDeleteRefused as exc:
        return exc.reason
    return None


class _ActionRead:
    def __init__(self, *, caller: Any, client_scope: str | None, scan=None):
        self.installation = install_id()
        cfg = load_agent_runtime_config()
        roster = ensure_persisted_personas(cfg)
        self.scan = scan if scan is not None else PersonaInstanceStore().scan_all()
        self.exact = ExactInstances(scan=self.scan)
        self.roster = {p.id: p for p in roster}
        self.inventory = None
        self.permissions = {key: _principal_refusal(key, caller, client_scope) for key in _Action}
        trusted = getattr(caller, "kind", None) in {CALLER_STDIO_OWNER, CALLER_LOCAL_CONSOLE}
        self.disclose = trusted and client_scope is None
        self.readable = readable_chat_ids((i.default_chat_session_id for i in self.scan.instances),
                                         client_scope=client_scope)
        self.deletions: dict[str, str | None] = {}
        self.profiles: dict[tuple, str | None] = {}
        try:
            self.inventory = DeleteInventory(
                self.roster, {p.id for p in persona_records_from_config(cfg)}, self.scan,
                RealmStore().list_all(include_archived=True), WorkspaceStore().list_all(include_archived=True),
            )
            self.impact = RealmImpact(self.inventory, disclose=self.disclose)
        except Exception:
            _LOG.warning("Agent sharing inventory unavailable", exc_info=True)
            self.impact = None

    def facts(self, persona: AgentPersona, instance: PersonaInstance | None, *,
              kind: str | None = None, canonical_id: str | None = None) -> dict:
        if not self.installation:
            return _unavailable("installation_unavailable")
        persona_target = target_for(persona, installation=self.installation)
        target = target_for(persona, instance, kind=kind, installation=self.installation, canonical_id=canonical_id)
        impact = self.impact.for_subject(persona, instance, kind=kind) if self.impact else unknown_impact()
        profile_key = (persona.id, getattr(instance, "profile_id", None), getattr(instance, "role", None))
        if profile_key not in self.profiles:
            self.profiles[profile_key] = _profile_reason(persona, instance)
        problem = self.profiles[profile_key]
        if persona.id not in self.deletions:
            self.deletions[persona.id] = (_deletion_reason(persona, self.inventory)
                                           if self.inventory else "impact_unknown")
        edit_problem = problem or impact["reason"]
        if not instance and not agent_path(persona.id).is_file():
            edit_problem = edit_problem or "persona_not_persisted"
        reasons = {
            _Action.EDIT: edit_problem,
            _Action.COPY: problem,
            _Action.DELETE: self.deletions[persona.id] or impact["reason"],
            _Action.PLACE: problem or ("persona_not_persisted" if persona.id not in self.roster else None),
            _Action.OPEN: problem or _chat_reason(instance, self.readable),
        }
        requirements = {
            _Action.EDIT: "copy" if edit_problem == "persona_not_persisted" else "review",
            _Action.COPY: "none",
            _Action.DELETE: "review" if impact["shared_across_realms"] else "none",
            _Action.PLACE: "copy" if reasons[_Action.PLACE] == "persona_not_persisted" else "select_workspace",
            _Action.OPEN: "none" if instance else "select_instance",
        }
        actions = {}
        for action in _Action:
            subject = persona_target if action in {_Action.PLACE, _Action.DELETE} else target
            reason = self.permissions[action] or reasons[action]
            if self.permissions[action]:
                actions[action.value] = _action_offer(reason)
            else:
                actions[action.value] = _action_offer(reason, subject, requirements[action])
        return {"actions": actions, "impact": impact}

    def for_row(self, row: dict) -> dict:
        persona_id = row.get("persona_id")
        instance_id = row.get("persona_instance_id") or row.get("instance_id")
        principal, reason = _agent_action_subject(persona_id, self.roster)
        if reason:
            return _unavailable(reason)
        if not instance_id:
            facts = self.facts(principal, None)
            placements = row.get("placements", ())
            if len(placements) == 1:
                # Reuse the exact seat's offer, including scope and loaded-chat checks.
                seat = self._seat_facts(principal, placements[0]["persona_instance_id"], placements[0])
                facts["actions"][_Action.OPEN] = seat["actions"][_Action.OPEN]
            return facts
        return self._seat_facts(principal, instance_id, row)

    def _seat_facts(self, principal, instance_id, row):
        try:
            canonical, instance = self.exact.resolve(instance_id)
        except TargetRefused as exc:
            return _unavailable(exc.reason)
        if instance.id != canonical or instance.persona_id != principal.id:
            return _unavailable("target_mismatch")
        if row.get("workspace_id", instance.workspace_id) != instance.workspace_id:
            return _unavailable("target_mismatch")
        return self.facts(principal, instance, canonical_id=canonical)

    def omissions(self, result: dict, workspace_id: str | None, realm_id: str | None) -> dict:
        """Only visible, decoded seats contribute. An unreadable count cannot be scoped."""
        if not self.disclose or self.scan.unreadable or self.impact is None or self.exact.unavailable:
            return _omission_counts(Counter(), complete=False)
        if "persona_instances" not in result and "available_personas" not in result:
            return _omission_counts(Counter(), complete=True)
        reasons = Counter()
        seen = set()
        returned = {row["persona_instance_id"] for row in result.get("persona_instances", ())}
        for seat in self.scan.instances:
            if workspace_id is not None and seat.workspace_id != workspace_id:
                reasons["outside_workspace"] += 1
                continue
            if realm_id is not None and self.impact.workspace_realms.get(seat.workspace_id) != realm_id:
                reasons["outside_realm"] += 1
                continue
            try:
                canonical, _ = self.exact.resolve(seat.id)
            except TargetRefused as exc:
                reasons[exc.reason] += 1
                continue
            if canonical in seen:
                reasons["alias"] += 1
            elif "persona_instances" in result and canonical not in returned:
                reasons["recent_limit"] += 1
            seen.add(canonical)
        return _omission_counts(reasons, complete=True)


def _omission_counts(reasons: Counter, *, complete: bool) -> dict:
    elsewhere = reasons["outside_workspace"] + reasons["outside_realm"]
    collapsed = reasons["alias"] + reasons["recent_limit"]
    return {"unresolved": sum(reasons.values()) - elsewhere - collapsed, "elsewhere": elsewhere,
            "collapsed": collapsed, "by_reason": dict(reasons), "complete": complete}


def agent_action_facts(persona: AgentPersona, instance: PersonaInstance | None = None, *,
                       caller: Any, client_scope: str | None = None, kind: str | None = None) -> dict:
    """The same rules that decorate lists, evaluated afresh for a single review."""
    try:
        return _ActionRead(caller=caller, client_scope=client_scope).facts(persona, instance, kind=kind)
    except Exception:
        _LOG.warning("Agent action facts unavailable", exc_info=True)
        return _unavailable("authority_unavailable")


def authorize_agent_action(action: str, persona: AgentPersona, instance: PersonaInstance | None = None, *,
                           caller: Any, client_scope: str | None = None, new_session: bool = False,
                           session_id: str | None = None) -> str | None:
    """Return the refusal reason at the mutation boundary. Never accept a caller-supplied offer."""
    key = _Action(action)
    refusal = _principal_refusal(key, caller, client_scope)
    if refusal:
        return refusal
    def review_reason() -> str | None:
        facts = agent_action_facts(persona, instance, caller=caller, client_scope=client_scope)
        return facts["actions"][key]["reason"]

    def open_reason() -> str | None:
        problem = _profile_reason(persona, instance)
        if problem:
            return problem
        # The card opens the loaded root. The Chats door authorizes explicit
        # rebinds and new roots against their own owners, never the current one.
        if instance and (new_session or (session_id and session_id != instance.default_chat_session_id)):
            return None
        roots = [instance.default_chat_session_id] if instance else []
        return _chat_reason(instance, readable_chat_ids(roots, client_scope=client_scope))

    def source_reason() -> str | None:
        return _profile_reason(persona, instance)

    check = {
        _Action.EDIT: review_reason,
        _Action.DELETE: review_reason,
        _Action.COPY: source_reason,
        _Action.PLACE: source_reason,
        _Action.OPEN: open_reason,
    }
    return check[key]()


def authorize_action_ids(action: str, persona_id: str, instance_id: str | None = None, *,
                         caller: Any = None, client_scope: str | None = None, new_session: bool = False,
                         session_id: str | None = None) -> str | None:
    """Require the exact stored source for an addressed action, including the persona binding."""
    try:
        roster = {p.id: p for p in ensure_persisted_personas()}
        persona, reason = _agent_action_subject(persona_id, roster)
        if reason:
            return reason
        if persona.id != persona_id and (instance_id is not None or action != _Action.COPY):
            return "target_mismatch"
        if persona.id not in roster and action == _Action.PLACE:
            return _profile_reason(persona, None) or "persona_not_persisted"
        instance = None
        if instance_id is not None:
            canonical, instance = ExactInstances().resolve(instance_id)
            if canonical != instance_id or instance.id != canonical:
                return "target_mismatch"
        return authorize_agent_action(action, persona, instance,
                                      caller=SERVICE_DEFAULT_CALLER if caller is None else caller,
                                      client_scope=client_scope, new_session=new_session, session_id=session_id)
    except TargetRefused as exc:
        return exc.reason
    except Exception:
        _LOG.warning("Agent action checks unavailable", exc_info=True)
        return "authority_unavailable"


def action_inventory(caller, client_scope, scan=None):
    """Bind offers and revisions to the roster used for this answer."""
    try:
        return _ActionRead(caller=caller, client_scope=client_scope, scan=scan)
    except Exception:
        _LOG.warning("Agent inventory unavailable", exc_info=True)
        return None


def enrich_agent_read(result: dict, *, caller: Any, client_scope: str | None = None,
                      workspace_id: str | None = None, realm_id: str | None = None) -> dict:
    return project_agent_read(result, action_inventory(caller, client_scope), client_scope, workspace_id, realm_id)


def project_agent_read(result, index, client_scope, workspace_id=None, realm_id=None):
    """Copy the RPC projections. Never annotate shared cached domain rows in place."""
    from agent_runtime.chats import visible_goal_ids

    visible = visible_goal_ids((i.goal_id for i in index.scan.instances), client_scope) if index else frozenset()

    def enriched(row: dict) -> dict:
        try:
            facts = index.for_row(row) if index else _unavailable("authority_unavailable")
        except Exception:
            _LOG.warning("Agent row unavailable", exc_info=True)
            facts = _unavailable("authority_unavailable")
        if client_scope is not None and row.get("goal_id") and row["goal_id"] not in visible:
            row = {**row, "goal_id": None}
        return {**row, **facts}

    answer = dict(result)
    lists = {"agents", "available_personas", "persona_instances", "unlisted_instances"}.intersection(result)
    for field in lists:
        answer[field] = [enriched(row) for row in result[field]]
    if lists:
        answer["hidden"] = index.omissions(result, workspace_id, realm_id) if index else _omission_counts(Counter(), complete=False)
    if isinstance(result.get("persona"), dict):
        answer["persona"] = enriched(result["persona"])
    if "persona_id" in result:
        answer = enriched(answer)
    if isinstance(result.get("persona_instance"), dict):
        answer["persona_instance"] = enriched(result["persona_instance"])
    return answer
