"""Whose facts a read answers, declared for every read-tier method, and the workspace fence for the account-owned ones.

Row ``RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE`` (owner ruling 2026-12-18). A read
that answers a fact placed in a workspace (the workspace itself, its realm, its agents, office, skills, an
agent's steering or operator channel) answers it only where THE workspace access rule
(``agent_runtime/workspace_access/access.py::AccessCheck``) allows the asking reader: the dispatcher's checked account
(``artifact_readers.artifact_reader``; a paired device's is the one its pairing bound, whether or not it named one)
or this install's own unscoped operator. A workspace the reader may not read answers exactly as a missing one does
(``not_found``), and a membership the rule could not check answers ``membership_unavailable`` (a single read) or
``complete: false`` (a list), never "not yours".

:data:`READ_ACCOUNTS` declares every read-tier method, with its evidence:

* :attr:`Answers.WORKSPACE`: through this fence (or, for discussions, through ``account_workspaces``, the same rule);
* :attr:`Answers.CHAT`: a chat's or mission's record, through the chats' owner rule (``ArtifactReader.admits``,
  ``readable_chat_ids``), outside the workspace ruling;
* :attr:`Answers.INSTALL`: facts no account owns (this install's catalogs, health, providers, characters, pets);
* :attr:`Answers.LOCAL`: ``LOCAL_CONSOLE_METHODS``, the machine owner's alone, so no paired account reaches it;
* :attr:`Answers.CALLER`: the calling device's or peer's own record, answered as that authenticated caller.

A console-tier call that changes a server realm's workspace, realm or agent declares what it changes with
:func:`changes`, and a paired caller's is answered only where its account may publish that realm now. One that only
tells of a workspace, a realm or an agent declares it with :func:`reads`, and is answered by the same rule as a
read-tier method; the boards ask :func:`workspace_reader`.

``test_read_accounts.py`` fails for a read-tier method with no declaration, and for a WORKSPACE method a paired
device's account would not reach (its published params must list ``client_scope``).
"""

from __future__ import annotations

import functools

from collections.abc import Callable, Collection
from dataclasses import replace
from enum import StrEnum
from typing import Any

from agent_runtime.serve_methods import ERR_HANDLER_FAILED, ERR_NOT_FOUND, RpcContext, err

__layer__ = "lanes"

__all__ = [
    "READ_ACCOUNTS",
    "Answers",
    "InstancePlaces",
    "access_check",
    "changes",
    "list_notice_access",
    "push_lane",
    "push_reader",
    "push_watch",
    "on_this_account",
    "readable_placements",
    "reads",
    "refusal",
    "where_it_may_publish",
    "workspace_reader",
]


class Answers(StrEnum):
    WORKSPACE = "workspace"
    CHAT = "chat"
    INSTALL = "install"
    LOCAL = "local"
    CALLER = "caller"


_W, _C, _I, _L, _P = Answers.WORKSPACE, Answers.CHAT, Answers.INSTALL, Answers.LOCAL, Answers.CALLER
_DISCUSSION = (_W, "discussions: native_context.authorized_workspaces -> workspaces.account_workspaces (the rule), "
                   "records by their owner")

#: method -> (whose facts it answers, the evidence). Every read-tier method, none left unchecked.
READ_ACCOUNTS: dict[str, tuple[Answers, str]] = {
    "peer.ping": (_P, "PEER_METHOD_ALLOWLIST: a peer's liveness answer about this install, no workspace fact"),
    "peer.roster.list": (_P, "PEER_METHOD_ALLOWLIST: the roster this install shares with that proven peer"),
    "runtime.admission.status": (_I, "this machine's model-load pools and reservations"),
    "runtime.build.status": (_I, "this install's build"),
    "runtime.character.portrait": (_W, "fenced: an agent's portrait, by the agent's workspace"),
    "runtime.characters.cells": (_I, "the install's character library"),
    "runtime.characters.list": (_I, "the install's character library"),
    "runtime.characters.sprite": (_I, "the install's character library"),
    "runtime.characters.status": (_I, "the install's character library"),
    "runtime.characters.thumb": (_I, "the install's character library"),
    "runtime.default_model.get": (_I, "the install's default model"),
    "runtime.discussion.capabilities": (_I, "which discussion verbs this install serves"),
    "runtime.discussion.preset.list": _DISCUSSION,
    "runtime.discussion.roster": _DISCUSSION,
    "runtime.discussion.run.active": _DISCUSSION,
    "runtime.discussion.run.get": _DISCUSSION,
    "runtime.discussion.run.list": _DISCUSSION,
    "runtime.discussion.subscribe": _DISCUSSION,
    "runtime.discussion.table.get": _DISCUSSION,
    "runtime.discussion.table.list": _DISCUSSION,
    "runtime.discussion.workspaces": _DISCUSSION,
    "runtime.events.after": (_C, "lens._caller_store: the asking account's own Lens journal"),
    "runtime.gateway.call.calls": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.gateway.devices.list": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.gateway.id": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.gateway.listen.subscribe": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.gateway.peers.list": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.gateway.peers.subscribe": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.gateway.reverse.held": (_P, "what this computer holds from the authenticated phone itself"),
    "runtime.gateway.reverse.lanes": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.gateway.reverse.offer": (_P, "the authenticated phone's own grant offer"),
    "runtime.gateway.reverse.withdraw": (_P, "the authenticated phone's own grant withdrawal"),
    "runtime.health": (_I, "this serve's health"),
    "runtime.lists.subscribe": (_W, "fenced at delivery: workspaces, realms and agents notices by the rule; chats "
                                    "and missions by their owner rule; calls to the operator alone"),
    "runtime.jobs.record": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.loaded_code": (_L, "LOCAL_CONSOLE_METHODS"),
    "runtime.local_llama.setup.capabilities": (_I, "this machine's local model runtime"),
    "runtime.local_llama.status": (_I, "this machine's local model runtime"),
    "runtime.local_models.readiness": (_I, "whether this machine could run a local model"),
    "runtime.office.get": (_W, "fenced: the workspace's office"),
    "runtime.office.subscribe": (_W, "fenced: the workspace's office, at subscribe and at each push"),
    "runtime.persona.chat.get": (_C, "chat_history.read_persona_chat(client_scope): the chat's owner rule"),
    "runtime.persona.get": (_W, "the install's template; its placements fenced to the readable workspaces"),
    "runtime.persona.instance.detail": (_W, "fenced: the agent's workspace (a persona id answers its template)"),
    "runtime.persona.instance.list": (_W, "fenced: the workspace or realm asked, or the readable workspaces' newest"),
    "runtime.persona.instance.removals": (_W, "fenced: the workspace the agent sat in; who did it by its own workspace, "
                                              "a device by its account"),
    "runtime.persona.instance.resolve": (_W, "fenced: an id the reader may not read is not resolved"),
    "runtime.persona.instance.steering": (_W, "fenced: the workspace, and each parent's own workspace"),
    "runtime.persona.instance.subscribe": (_W, "fenced: the workspace, at subscribe and at each push"),
    "runtime.persona.list": (_W, "the install's templates; their placements fenced to the readable workspaces"),
    "runtime.pets.thumb": (_I, "the install's pet library"),
    "runtime.profile.identity.get": (_I, "an agent profile's identity, an install-wide template"),
    "runtime.profiles.avatar": (_I, "an agent profile's avatar, an install-wide template"),
    "runtime.profiles.faces": (_I, "an agent profile's faces, an install-wide template, as its avatar"),
    "runtime.prompt_observability.agent": (_W, "fenced: the agent's workspace; then only its own chat's prompt "
                                               "(ArtifactReader.admits)"),
    "runtime.provider.list": (_W, "the install's model providers; an agent named is fenced by its workspace"),
    "runtime.provider.models": (_I, "the install's model providers"),
    "runtime.provider.usage": (_W, "the install's model providers; an agent named is fenced by its workspace"),
    "runtime.realm.agent_rekeys.resolve": (_C, "realm.py: resource-checked rekeys, hidden and unknown alike"),
    "runtime.realm.get": (_W, "fenced: the realm, by the rule's realm answer"),
    "runtime.realm.list": (_W, "fenced: the readable realms"),
    "runtime.realm.skills.list": (_W, "fenced: the realm, by the rule's realm answer"),
    "runtime.skills.catalog": (_C, "ArtifactReader.admits: a catalog hash an account's own chat carried"),
    "runtime.skills.installed.list": (_I, "the install's skill catalog"),
    "runtime.skills.links.list": (_W, "fenced: both realms of each link, by the rule's realm answer"),
    "runtime.speech.call_settings": (_I, "the install's speech settings"),
    "runtime.speech.status": (_I, "the install's speech engines"),
    "runtime.workspace.get": (_W, "fenced: the workspace"),
    "runtime.workspace.list": (_W, "fenced: the readable workspaces, scope.kind 'account'"),
    "runtime.workspace.skills.list": (_W, "fenced: the workspace"),
}


def access_check(params: dict, context: RpcContext | None):
    """The rule's check for this request's reader (no context: this install's own code, the operator)."""

    from agent_runtime.rpc_methods.artifact_readers import artifact_reader
    from agent_runtime.workspace_access import OPERATOR, AccessCheck

    return AccessCheck(OPERATOR if context is None else artifact_reader(params, context))


def push_watch(params: dict, context: RpcContext, workspace_id: str):
    """What a subscription to pushes about a workspace is registered with: the watch that asks a paired caller's
    account again at each push, or ``None`` for this computer's own console, told at once."""

    from agent_runtime.serve import AskedWatch
    from agent_runtime.serve_methods import is_machine_owner

    if is_machine_owner(context.caller):
        return None

    return AskedWatch(context.connection_key, workspace_id, push_lane(params, context),
                      functools.partial(push_reader, params, context))


def push_lane(params: dict, context: RpcContext) -> str:
    """Whose pushes wait together: an account's paired connections; this computer's own console by itself."""

    from agent_runtime.serve_methods import is_machine_owner

    if is_machine_owner(context.caller) or not params.get("client_scope"):
        return f"connection {context.connection_key}"
    return params["client_scope"]


def push_reader(params: dict, context: RpcContext):
    """Who a subscription's pushes go to now; ``ConversationOwnerError`` once its pairing is gone or another account's."""

    from agent_runtime.rpc_methods.artifact_readers import artifact_reader
    from agent_runtime.serve_methods import caller_client_scope
    from agent_runtime.vocabulary import CALLER_DEVICE

    if context.principal is not None:
        context.principal.require_live()
    if getattr(context.caller, "kind", None) == CALLER_DEVICE:
        # MUTATION: drop this and test_asked_pushes' device paired to another account since is told.
        caller_client_scope(params, context.caller)
    return artifact_reader(params, context)


def readable_agents(params: dict, context: RpcContext | None) -> Callable[[Any], bool]:
    """Whether this request's reader may read an agent now, each asked once for all it is asked about."""

    from agent_runtime.workspace_access import Access

    check = access_check(params, context)
    return lambda agent: check.instance(agent) is Access.ALLOWED


def refusal(rid: Any, answer, key: str, value: Any, missing: Callable[[], dict] | None = None) -> dict | None:
    """The frame a read answers for a rule answer that is not ALLOWED (``None`` when it is): ``membership_unavailable``
    for UNKNOWN, else exactly the method's own answer for a missing id (*missing*; default ``not_found``)."""

    from agent_runtime.workspace_access import Access

    if answer is Access.ALLOWED:
        return None
    if answer is Access.UNKNOWN:
        return err(rid, ERR_HANDLER_FAILED, "Membership could not be checked; try again.",
                   {"reason": "membership_unavailable", key: value})
    if missing is not None:
        return missing()
    # MUTATION: answer a distinct reason for DENIED and test_read_accounts' stranger tells it from a missing id.
    return err(rid, ERR_NOT_FOUND, f"No such {key.removesuffix('_id')}.", {"reason": "not_found", key: value})


def changes(*keys: str, when: Callable[[dict], bool] = lambda params: True, pulls: bool = False,
            holds: Callable[[dict], dict[str, str | Collection[str]]] = lambda params: {},
            missing: Callable[[Any, str, Any], dict] | None = None):
    """Declare, under ``@method``, the params naming what a call changes (``workspace_id``, ``realm_id``, an agent's id;
    dotted for a nested one). A paired caller's call on a SERVER realm's workspace, realm or agent then runs only if
    its account may ``publish`` that realm now, asked of THE access rule; else it answers as a missing thing does,
    before any param is judged. The proof is this install's own credential: one sent inline names the server that
    vouches for it, so it proves nothing here. What no account owns any paired device changes, as the owner's own
    (owner ruling 2026-12-21, in place of 2026-12-18's; row
    ``RT-PKG-A-PAIRED-ACCOUNT-CHANGES-NO-LOCAL-AGENTS-MODEL-PROFILE-SKILLS-OR-PERMISSIONS``). A call that only takes
    what the realm already shares (*pulls*) needs no ``publish`` of this namespace's own account.
    *holds* names the agents that what the call replaces, removes or changes belongs to, one or several by the param that names the thing:
    asked too, and answered by that param alone. *missing* (rid, param, value): the method's own answer for an id that
    names nothing."""

    def declare(handler):
        @functools.wraps(handler)
        def fenced(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
            from agent_runtime.serve_methods import defer_or_inline, is_machine_owner

            if context is None or is_machine_owner(context.caller) or not isinstance(params, dict) or not when(params):
                return handler(rid, params, context)
            named = [(_last(key), *found) for key in keys for found in _server_realms(key, params)]
            # MUTATION: leave these out and test_paired_account_writes' stranger takes a chat from the team's agent.
            named += [(key, params.get(key), realm) for key, held in holds(params).items()
                      for agent in ([held] if isinstance(held, str) else held)
                      for _, realm in _server_realms("persona_instance_id", {"persona_instance_id": agent})]
            if not named:
                return handler(rid, params, context)

            def answer() -> dict:
                from agent_runtime.workspace_access import Access, AccessCheck, Intent

                reader = _asker(context)
                # MUTATION: ask WRITE always and test_known_rights' pull-only phone cannot take the realm's changes.
                check = AccessCheck(reader, intent=Intent.READ if pulls and reader.own else Intent.WRITE)
                # MUTATION: skip this loop and test_paired_account_writes' stranger changes another account's realm.
                for key, value, realm in named:
                    # Whose a realm with no record was cannot be told: this namespace's own account goes on with it.
                    # MUTATION: answer ALLOWED to all and test_a_realm_with_no_record's stranger does too.
                    told = check.realm(realm) if realm else Access.ALLOWED if reader.own else Access.DENIED
                    frame = refusal(rid, told, key, value,
                                    missing=functools.partial(missing, rid, key, value) if missing else None)
                    if frame is not None:
                        return frame
                return handler(rid, params, replace(context, spawn_reply=None))

            # The backend is asked, so off the reader lane; the handler then answers on that worker.
            return defer_or_inline(rid, "account_fence.changes", context, answer)

        fenced.changes = keys
        return fenced

    return declare


def where_it_may_publish(*keys: str, so: str):
    """Under :func:`changes`, which asks for a paired device: this computer's own account changes nothing a realm shares
    that it is known only to read, as it adds no agent there; *so* ends the sentence it hears. Nobody could say, or a
    realm with no server: the call goes on."""

    def declare(handler):
        @functools.wraps(handler)
        def asked(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
            from agent_runtime.serve_methods import defer_or_inline

            named = [(key, *found) for key in keys for found in _server_realms(key, params)] if isinstance(params, dict) else []
            if not named:
                return handler(rid, params, context)

            def answer() -> dict:
                from agent_runtime.workspace_access import account_may_only_read

                for key, value, realm in named:
                    # MUTATION: skip this and test_what_a_realm_shares_where_you_may_only_read is changed.
                    if realm is not None and account_may_only_read(realm):
                        shared = "this realm" if key == "realm_id" else "the realm this workspace is shared in"
                        return err(rid, ERR_HANDLER_FAILED, f"This account may only read {shared}, so {so}. "
                                   "Someone who may publish the realm can do it.", {"reason": "role_insufficient", key: value})
                return handler(rid, params, context and replace(context, spawn_reply=None))

            # The backend may be asked, so off the reader lane.
            return defer_or_inline(rid, "account_fence.where_it_may_publish", context, answer)

        return asked

    return declare


def reads(*keys: str, missing: Callable[[Any, str, Any], dict] | None = None):
    """Declare, under ``@method`` of a console-tier call that tells of what its params name and changes nothing, those
    params (as :func:`changes` names them). A paired caller's is answered where its account may read each now; else as a
    missing thing is (*missing* as :func:`changes` takes it; default ``not_found``)."""

    def declare(handler):
        @functools.wraps(handler)
        def fenced(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
            from agent_runtime.serve_methods import defer_read, is_machine_owner

            if context is None or is_machine_owner(context.caller) or not isinstance(params, dict):
                return handler(rid, params, context)

            def answer() -> dict:
                from agent_runtime.workspace_access import AccessCheck

                check = AccessCheck(_asker(context))
                for key in keys:
                    ask = {"realm_id": check.realm, "workspace_id": check.workspace}.get(_last(key), check.instance)
                    value, ids = _ids(key, params)
                    unknown = functools.partial(missing, rid, _last(key), value) if missing else None
                    # MUTATION: skip this loop and test_a_console_read_tells_a_stranger_nothing reads the team's level.
                    for thing in _stored(_last(key), ids):
                        if (frame := refusal(rid, ask(thing), _last(key), value, missing=unknown)) is not None:
                            return frame
                return handler(rid, params, replace(context, spawn_reply=None))

            return defer_read(rid, "account_fence.reads", context, answer)

        fenced.reads = keys
        return fenced

    return declare


def realm_read_refusal(rid: Any, context: RpcContext | None, realm_id: str, missing: Callable[[], dict]) -> dict | None:
    """For a realm a console-tier call only takes something from: the frame a paired caller gets when its account may
    not read that realm now (*missing*: the method's own answer for a thing that is not there), else None."""

    from agent_runtime.serve_methods import is_machine_owner
    from agent_runtime.workspace_access import AccessCheck

    if context is None or is_machine_owner(context.caller):
        return None
    check = AccessCheck(_asker(context))
    return next((frame for realm in _stored("realm_id", {realm_id})
                 if (frame := refusal(rid, check.realm(realm), "realm_id", realm_id, missing=missing))), None)


def workspace_reader(context: RpcContext | None) -> Callable[[str | None], bool | None] | None:
    """Whether a paired caller's account may read what is placed in a workspace now (``None``: it could not be checked),
    each asked once; ``None`` for this computer's own console, which reads all of it. The personal board's id is asked
    as :func:`on_this_account`."""

    from agent_runtime.serve_methods import is_machine_owner
    from agent_runtime.work import PERSONAL_BOARD_ID
    from agent_runtime.workspace_access import Access, AccessCheck

    if context is None or is_machine_owner(context.caller):
        return None
    check, told = AccessCheck(_asker(context)), {Access.ALLOWED: True, Access.UNKNOWN: None}
    # MUTATION: ask ``placed`` for it too and test_what_is_the_accounts_own's other account lists the personal board.
    return functools.cache(lambda workspace_id: on_this_account(context) if workspace_id == PERSONAL_BOARD_ID
                           else told.get(check.placed(workspace_id), False))


def on_this_account(context: RpcContext | None) -> bool:
    """Whether the caller is this computer's console or proven to be on its own account (``ChatPrincipal.own``): who
    reads and changes what no workspace holds, the schedules and the personal board."""

    from agent_runtime.serve_methods import is_machine_owner

    return context is None or is_machine_owner(context.caller) or (
        context.principal is not None and context.principal.own)


def _asker(context: RpcContext):
    """The dispatcher's checked account: a strict verb is handed no ``client_scope`` param."""

    from agent_runtime.workspace_access import AccessReader

    asker = context.principal
    return AccessReader(None, False) if asker is None else AccessReader(asker.client_scope, False, asker.own)


def _last(key: str) -> str:
    return key.rpartition(".")[2]


def _ids(key: str, params: dict) -> tuple[Any, set[str]]:
    """What ``params[key]`` names, as sent and as the handlers clean it, so no spelling of it passes unasked."""

    from agent_runtime.vocabulary import safe_id

    value: Any = params
    for part in key.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    if key == "realm_id" and not value:
        from agent_runtime.workspace_admin import default_realm_id

        value = default_realm_id()  # where a workspace created with no realm lands
    return value, {str(value or "").strip(), safe_id(value)} - {"", None}


def _stored(kind: str, ids: set[str]) -> list[Any]:
    """The realms, workspaces or agents of *ids*; one that names nothing is the handler's to answer."""

    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.vocabulary import NotFound

    if kind not in ("realm_id", "workspace_id"):
        return _seats(kind, ids)
    store, found = (RealmStore if kind == "realm_id" else WorkspaceStore)(), []
    for item in ids:
        try:
            found.append(store.get(item))
        except (NotFound, FileNotFoundError):
            continue
    return found


def _server_realms(key: str, params: dict) -> list[tuple[Any, Any]]:
    """``(the id sent, its realm)`` for each server realm holding what ``params[key]`` names; the realm is None for a
    workspace whose realm has no record."""

    value, ids = _ids(key, params)
    if key == "realm_id":
        realms = _stored(key, ids)
    else:
        spaces = ids if key.endswith("workspace_id") else {seat.workspace_id for seat in _seats(key, ids)} - {"", None}
        homes = {home.realm_id for home in _stored("workspace_id", spaces) if home.realm_id}
        realms = [next(iter(_stored("realm_id", {realm_id})), None) for realm_id in homes]
    return [(value, realm) for realm in realms if realm is None or realm.server_id]


def _seats(key: str, ids: set[str]) -> list[Any]:
    """The agents *ids* name by id or alias; for a ``persona_id``, every agent placed from that template; for a
    ``session_id``, the agent that holds the chat."""

    from agent_runtime.agents import PersonaInstanceStore, instance_for_id, persona_instance_path
    from agent_runtime.chats import chat_agent

    if not ids:
        return []
    seats = list(PersonaInstanceStore().scan_all().instances)
    if key == "persona_id":
        return [seat for seat in seats if seat.persona_id in ids]
    if key == "session_id":
        held = [seat for seat in seats if seat.default_chat_session_id in ids]
        ids = {holder for item in ids if (holder := chat_agent(item))}
        return held + (_seats("persona_instance_id", ids) if ids else [])
    found = [instance_for_id(item, seats) for item in ids]
    paths = {persona_instance_path(item) for item in ids}
    return [pair[1] for pair in found if pair is not None] + [
        seat for seat in seats if persona_instance_path(seat.id) in paths]


class InstancePlaces:
    """Each agent by its canonical id or an alias, read once per operation, and the rule's answer for it."""

    def __init__(self, check):
        from agent_runtime.agents import PersonaInstanceStore

        self.check = check
        self._instances = list(PersonaInstanceStore().scan_all().instances)
        self._found: dict[str, Any] = {}

    def seat(self, instance_id: Any):
        """The agent *instance_id* names (its canonical id or an alias), or ``None``."""

        from agent_runtime.agents import instance_for_id

        if not isinstance(instance_id, str) or not instance_id:
            return None
        if instance_id not in self._found:
            found = instance_for_id(instance_id, self._instances)
            self._found[instance_id] = None if found is None else found[1]
        return self._found[instance_id]

    def answer(self, instance_id: Any):
        return self.check.instance(self.seat(instance_id))


def readable_placements(result: Any, check) -> Any:
    """A persona list's or template's answer with only the placements (and unlisted agents) in a workspace the
    reader may read; a list answer adds ``complete``, false when a placement's membership could not be checked
    (a template with one raises ``WorkspaceAccessUnknown``)."""

    from agent_runtime.workspace_access import Access, WorkspaceAccessUnknown

    if not isinstance(result, dict) or check.reader.unbounded:
        return result
    unknown: list[str] = []
    unasked = False

    def keep(workspace_id: Any) -> bool:
        if not isinstance(workspace_id, str) or not workspace_id:
            return False  # placed nowhere: the operator's alone
        nonlocal unasked
        answer = check.workspace(workspace_id)
        unasked |= answer.unasked
        if answer is Access.UNKNOWN:
            unknown.append(workspace_id)
        return answer is Access.ALLOWED

    def placed(row: Any) -> Any:
        if not isinstance(row, dict) or not isinstance(row.get("placements"), list):
            return row
        # MUTATION: keep every placement and test_read_accounts' stranger sees another account's placement.
        return {**row, "placements": [item for item in row["placements"]
                                      if isinstance(item, dict) and keep(item.get("workspace_id"))]}

    answer = placed(result)
    listing = any(isinstance(answer.get(field), list) for field in ("agents", "available_personas"))
    for field in ("agents", "available_personas"):
        if isinstance(answer.get(field), list):
            answer[field] = [placed(row) for row in answer[field]]
    if isinstance(answer.get("unlisted_instances"), list):
        answer["unlisted_instances"] = [row for row in answer["unlisted_instances"]
                                        if isinstance(row, dict) and keep(row.get("workspace_id"))]
    if listing:
        answer["complete"] = not unasked
    elif unknown:
        raise WorkspaceAccessUnknown(unknown[0])
    return answer


def list_notice_access(check, facts: dict):
    """The rule's answer for hearing one ``runtime.lists.changed`` notice about workspaces, realms, agents or calls, asked
    at delivery (other kinds keep their own audience). A workspace no longer stored is heard by whoever reads the realm
    it named, or by every account for a local one (it named none)."""

    from agent_runtime.workspace_access import Access

    hears = _notice_rules().get(facts.get("kind"))
    return Access.ALLOWED if hears is None or check.reader.unbounded else hears(check, facts)


def _hears_workspace(check, facts: dict):
    from agent_runtime.workspace_access import Access

    answer = check.workspace(facts.get("workspace_id") or None)
    if answer is Access.MISSING:
        realm_id = facts.get("realm_id")
        return check.realm(realm_id) if realm_id else Access.ALLOWED
    # MUTATION: return ALLOWED here and test_read_accounts' stranger hears another account's workspace move.
    return answer


def _hears_realm(check, facts: dict):
    """An archived realm answers its members no more, so its archiving is heard by whoever could read it until then."""

    from dataclasses import replace

    from agent_runtime.store import RealmStore
    from agent_runtime.vocabulary import NotFound
    from agent_runtime.workspace_access import Access

    realm = facts.get("realm_id") or ""
    if facts.get("change") == "realm.archived":
        try:
            # MUTATION: ask about the archived realm and test_only_its_readers_hear_a_realm_archived's member hears nothing.
            realm = replace(RealmStore().get(realm), archived=False)
        except NotFound:
            return Access.MISSING
    return check.realm(realm)


def _hears_agent(check, facts: dict):
    """An agent's notice names the workspaces it sits in; one placed in none is heard as its reads are
    (``AccessCheck.placed``). One it may read is enough; else one that could not be asked."""

    from agent_runtime.workspace_access import Access

    placed = [item for item in facts.get("workspace_ids") or () if isinstance(item, str) and item] or [None]
    unasked = None
    for item in placed:
        answer = check.placed(item)
        if answer is Access.ALLOWED:
            return answer
        unasked = unasked or (answer if answer.unasked else None)
    return unasked or Access.DENIED


def _hears_board(check, facts: dict):
    """A task board's notice is heard where the board is read (:func:`workspace_reader`)."""

    from agent_runtime.work import PERSONAL_BOARD_ID
    from agent_runtime.workspace_access import Access

    if facts.get("workspace_id") == PERSONAL_BOARD_ID:
        # MUTATION: return ALLOWED here and test_a_stranger_hears_no_notice_of_another_accounts_workspace hears the personal board.
        return Access.ALLOWED if check.reader.operator or check.reader.own else Access.DENIED
    return check.placed(facts.get("workspace_id"))


def _hears_calls(check, facts: dict):
    """A call notice is heard where ``runtime.gateway.call.calls`` is read: this computer's operator alone
    (``LOCAL_CONSOLE_METHODS``), never a paired device's account."""

    from agent_runtime.workspace_access import Access

    # MUTATION: return ALLOWED here and test_a_paired_device_never_hears_a_call_notice reddens.
    return Access.ALLOWED if check.reader.operator else Access.DENIED


@functools.cache
def _notice_rules() -> dict:
    """Which notice kinds are about workspace-placed facts, and the rule each is heard by."""

    from agent_runtime.serve import ListKind

    return {ListKind.WORKSPACES: _hears_workspace, ListKind.REALMS: _hears_realm, ListKind.AGENTS: _hears_agent,
            ListKind.CALLS: _hears_calls, ListKind.BOARDS: _hears_board}
