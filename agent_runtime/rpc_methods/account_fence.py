"""Whose facts a read answers, declared for every read-tier method, and the workspace fence for the account-owned ones.

Row ``RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE`` (owner ruling 2026-12-18). A read
that answers a fact placed in a workspace (the workspace itself, its realm, its agents, office, skills, an
agent's steering or operator channel) answers it only where THE workspace access rule
(``agent_runtime/workspace_access/access.py::AccessCheck``) allows the asking reader: the dispatcher's checked account
(``chat_prompt_context.artifact_reader``; a paired device's is the one its pairing bound, whether or not it named one)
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
:func:`changes`, and a paired caller's is answered only where its account may publish that realm now.

``test_read_accounts.py`` fails for a read-tier method with no declaration, and for a WORKSPACE method a paired
device's account would not reach (its published params must list ``client_scope``).
"""

from __future__ import annotations

import functools

from collections.abc import Callable
from dataclasses import replace
from enum import StrEnum
from typing import Any

from agent_runtime.serve import ERR_HANDLER_FAILED, ERR_NOT_FOUND, RpcContext, err

__layer__ = "lanes"

__all__ = [
    "READ_ACCOUNTS",
    "Answers",
    "InstancePlaces",
    "access_check",
    "changes",
    "list_notice_readable",
    "readable_placements",
    "refusal",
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
    "runtime.character.assignment.get": (_W, "fenced for kind instance (the agent's workspace); a persona's "
                                             "assignment is its install-wide template's"),
    "runtime.character.portrait": (_W, "fenced: an agent's portrait, by the agent's workspace"),
    "runtime.characters.cells": (_I, "the install's character library"),
    "runtime.characters.list": (_I, "the install's character library"),
    "runtime.characters.sprite": (_I, "the install's character library"),
    "runtime.characters.status": (_I, "the install's character library"),
    "runtime.characters.thumb": (_I, "the install's character library"),
    "runtime.default_model.get": (_I, "the install's default model"),
    "runtime.discussion.capabilities": (_I, "which discussion verbs this install serves"),
    "runtime.discussion.preset.get": _DISCUSSION,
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
    "runtime.gateway.listen.get": (_L, "LOCAL_CONSOLE_METHODS"),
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
    "runtime.local_llama.setup.capabilities": (_I, "this machine's local model runtime"),
    "runtime.local_llama.status": (_I, "this machine's local model runtime"),
    "runtime.messaging.status": (_I, "this install's messaging gateways"),
    "runtime.messaging.status.subscribe": (_I, "this install's messaging gateways"),
    "runtime.messaging.status.unsubscribe": (_I, "this install's messaging gateways"),
    "runtime.office.get": (_W, "fenced: the workspace's office"),
    "runtime.office.subscribe": (_W, "fenced: the workspace's office, at subscribe"),
    "runtime.office.unsubscribe": (_I, "drops this connection's own watch; answers no fact"),
    "runtime.operator.channel.get": (_W, "fenced: the channel's agent's workspace"),
    "runtime.operator.channel.list": (_W, "fenced: the readable workspaces' agents' channels"),
    "runtime.persona.chat.get": (_C, "chats.read_persona_chat(client_scope): the chat's owner rule"),
    "runtime.persona.chat.list": (_C, "chats.read_persona_chat_list(client_scope): the chat's owner rule"),
    "runtime.persona.chat.trace": (_C, "chats.read_owned_persona_chat_trace: the chat's owner rule"),
    "runtime.persona.get": (_W, "the install's template; its placements fenced to the readable workspaces"),
    "runtime.persona.instance.detail": (_W, "fenced: the agent's workspace (a persona id answers its template)"),
    "runtime.persona.instance.list": (_W, "fenced: the workspace or realm asked, or the readable workspaces' newest"),
    "runtime.persona.instance.resolve": (_W, "fenced: an id the reader may not read is not resolved"),
    "runtime.persona.instance.steering": (_W, "fenced: the workspace, and each parent's own workspace"),
    "runtime.persona.instance.subscribe": (_W, "fenced: the workspace, at subscribe"),
    "runtime.persona.list": (_W, "the install's templates; their placements fenced to the readable workspaces"),
    "runtime.persona.prewarm": (_I, "warms a template's visibility memos; answers no fact"),
    "runtime.pets.gallery": (_I, "the install's pet library"),
    "runtime.pets.sprite": (_I, "the install's pet library"),
    "runtime.pets.thumb": (_I, "the install's pet library"),
    "runtime.profile.identity.get": (_I, "an agent profile's identity, an install-wide template"),
    "runtime.profiles.avatar": (_I, "an agent profile's avatar, an install-wide template"),
    "runtime.prompt_observability.agent": (_W, "fenced: the agent's workspace; then only its own chat's prompt "
                                               "(ArtifactReader.admits)"),
    "runtime.prompt_observability.revision": (_W, "fenced: the agent's workspace; then only its own chat's prompt "
                                                  "(ArtifactReader.admits)"),
    "runtime.provider.list": (_I, "the install's model providers"),
    "runtime.provider.models": (_I, "the install's model providers"),
    "runtime.provider.usage": (_I, "the install's model providers"),
    "runtime.realm.agent_rekeys.resolve": (_C, "realm.py: resource-checked rekeys, hidden and unknown alike"),
    "runtime.realm.get": (_W, "fenced: the realm, by the rule's realm answer"),
    "runtime.realm.list": (_W, "fenced: the readable realms"),
    "runtime.realm.skills.list": (_W, "fenced: the realm, by the rule's realm answer"),
    "runtime.skills.catalog": (_C, "ArtifactReader.admits: a catalog hash an account's own chat carried"),
    "runtime.skills.installed.get": (_I, "the install's skill catalog"),
    "runtime.skills.installed.list": (_I, "the install's skill catalog"),
    "runtime.speech.call_settings": (_I, "the install's speech settings"),
    "runtime.speech.status": (_I, "the install's speech engines"),
    "runtime.workspace.get": (_W, "fenced: the workspace"),
    "runtime.workspace.list": (_W, "fenced: the readable workspaces, scope.kind 'account'"),
    "runtime.workspace.skills.list": (_W, "fenced: the workspace"),
}


def access_check(params: dict, context: RpcContext | None):
    """The rule's check for this request's reader (no context: this install's own code, the operator)."""

    from agent_runtime.rpc_methods.chat_prompt_context import artifact_reader
    from agent_runtime.workspace_access import OPERATOR, AccessCheck

    return AccessCheck(OPERATOR if context is None else artifact_reader(params, context))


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


def changes(*keys: str, when: Callable[[dict], bool] = lambda params: True):
    """Declare, under ``@method``, the params naming what a call changes (``workspace_id``, ``realm_id``, an agent's id;
    dotted for a nested one). A paired caller's call on a SERVER realm's workspace, realm or agent then runs only if
    its account may ``publish`` that realm now, asked of THE access rule; else it answers as a missing thing does,
    before any param is judged. The proof is this install's own credential: one sent inline names the server that
    vouches for it, so it proves nothing here. What no account owns is unchanged by this: any paired account. A caller
    on this namespace's own account is answered as this computer's own Eternia is (:func:`_on_this_account`)."""

    def declare(handler):
        @functools.wraps(handler)
        def fenced(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
            from agent_runtime.serve import defer_or_inline, is_machine_owner

            if context is None or is_machine_owner(context.caller) or not isinstance(params, dict) or not when(params):
                return handler(rid, params, context)
            named = [(key.rpartition(".")[2], *found) for key in keys for found in _server_realms(key, params)]
            if not named or _on_this_account(context):
                return handler(rid, params, context)

            def answer() -> dict:
                from agent_runtime.workspace_access import AccessCheck, AccessReader, Intent

                # The dispatcher's checked account: a strict verb is handed no ``client_scope`` param.
                scope = context.principal.client_scope if context.principal is not None else None
                check = AccessCheck(AccessReader(scope, False), intent=Intent.WRITE)
                # MUTATION: skip this loop and test_paired_account_writes' stranger changes another account's realm.
                for key, value, realm in named:
                    frame = refusal(rid, check.realm(realm), key, value)
                    if frame is not None:
                        return frame
                return handler(rid, params, replace(context, spawn_reply=None))

            # The backend is asked, so off the reader lane; the handler then answers on that worker.
            return defer_or_inline(rid, "account_fence.changes", context, answer)

        fenced.changes = keys
        return fenced

    return declare


def _on_this_account(context: RpcContext) -> bool:
    """Whether the caller is proven to be on the account this namespace belongs to, asked offline of what its pairing
    stored, never of the call or the hello. The account's Eternia pairs only a device it reads in its own account's
    device list, through ``runtime.gateway.introduce`` (this computer's console alone): the row then holds that
    device's account id, its machine and the account. A code typed at ``harness gateway pair`` stores no account id
    and proves nothing. Only an account's namespace (its Developer Edition sandbox too) has one account, so the base
    root and a profile's never answer yes; nor does one whose introduced devices name two accounts, since which is
    its own cannot be told. A phone's grant to a computer is held to the phone's live sign-in."""

    from agent_runtime.devices import list_devices, own_namespace, peer_store_root
    from agent_runtime.install_roots import namespace_kind
    from agent_runtime.vocabulary import CALLER_COMPUTER, CALLER_DEVICE, COMPUTER_GRANT_ACCOUNT, DEVICE_KIND_DEVICE

    caller, principal = context.caller, context.principal
    scope = principal.client_scope if principal is not None else None
    # MUTATION: skip this and test_paired_account_writes' base-root device changes the realm unasked.
    if not scope or namespace_kind(own_namespace()) not in ("account", "account-sandbox"):
        return False
    if caller.kind == CALLER_COMPUTER:
        current = principal.computer_grant_current
        return caller.computer_grant == COMPUTER_GRANT_ACCOUNT and current is not None and current()
    if caller.kind != CALLER_DEVICE or caller.device_kind != DEVICE_KIND_DEVICE:
        return False
    introduced = [row for row in list_devices(peer_store_root()) if row.account_device_id and row.machine_id]
    # MUTATION: drop this and the test's namespace holding two accounts' devices lets either change the realm.
    if {row.client_scope for row in introduced} != {scope}:
        return False
    return any(row.device_id == caller.device_id and row.machine_id == caller.machine_id
               and row.kind == DEVICE_KIND_DEVICE and not row.revoked and not row.expired for row in introduced)


def _server_realms(key: str, params: dict) -> list[tuple[Any, Any]]:
    """``(the id sent, its realm)`` for each server realm holding what ``params[key]`` names. An id is looked up as
    sent and as the handlers clean it, so no spelling of it passes unasked; one that names nothing is the handler's."""

    from agent_runtime.store import RealmStore, WorkspaceStore
    from agent_runtime.vocabulary import NotFound, safe_id

    value: Any = params
    for part in key.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    if key == "realm_id" and not value:
        from agent_runtime.workspace_admin import default_realm_id

        value = default_realm_id()  # where a workspace created with no realm lands
    ids = {str(value or "").strip(), safe_id(value)} - {"", None}

    def stored(store, item: str):
        try:
            return store.get(item)
        except (NotFound, FileNotFoundError):
            return None

    if key == "realm_id":
        realms = [stored(RealmStore(), item) for item in ids]
    else:
        spaces = ids if key.endswith("workspace_id") else {seat.workspace_id for seat in _seats(key, ids)} - {"", None}
        homes = [stored(WorkspaceStore(), item) for item in spaces]
        realms = [stored(RealmStore(), home.realm_id) for home in homes if home is not None and home.realm_id]
    return [(value, realm) for realm in realms if realm is not None and realm.server_id]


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

    def keep(workspace_id: Any) -> bool:
        if not isinstance(workspace_id, str) or not workspace_id:
            return False  # placed nowhere: the operator's alone
        answer = check.workspace(workspace_id)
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
        answer["complete"] = not unknown
    elif unknown:
        raise WorkspaceAccessUnknown(unknown[0])
    return answer


def list_notice_readable(facts: dict, params: dict, context: RpcContext) -> bool:
    """Whether a ``runtime.lists.changed`` notice about workspaces, realms or agents may reach this connection's
    reader, rechecked at delivery (other kinds keep their own audience). A workspace no longer stored is heard by
    whoever reads the realm it named, or by every account for a local one (it named none); a notice whose
    membership could not be checked is not sent (the next read answers ``complete: false``)."""

    hears = _notice_rules().get(facts.get("kind"))
    if hears is None:
        return True
    check = access_check(params, context)
    return check.reader.unbounded or hears(check, facts)


def _hears_workspace(check, facts: dict) -> bool:
    from agent_runtime.workspace_access import Access

    answer = check.workspace(facts.get("workspace_id") or None)
    if answer is Access.MISSING:
        realm_id = facts.get("realm_id")
        return not realm_id or check.realm(realm_id) is Access.ALLOWED
    # MUTATION: return True here and test_read_accounts' stranger hears another account's workspace move.
    return answer is Access.ALLOWED


def _hears_realm(check, facts: dict) -> bool:
    from agent_runtime.workspace_access import Access

    return check.realm(facts.get("realm_id") or "") is Access.ALLOWED


def _hears_agent(check, facts: dict) -> bool:
    """An agent's notice names the workspaces it sits in; one placed in none is heard as its reads are
    (``AccessCheck.placed``)."""

    from agent_runtime.workspace_access import Access

    placed = [item for item in facts.get("workspace_ids") or () if isinstance(item, str) and item] or [None]
    return any(check.placed(item) is Access.ALLOWED for item in placed)


def _hears_calls(check, facts: dict) -> bool:
    """A call notice is heard where ``runtime.gateway.call.calls`` is read: this computer's operator alone
    (``LOCAL_CONSOLE_METHODS``), never a paired device's account."""

    # MUTATION: return True here and test_a_paired_device_never_hears_a_call_notice reddens.
    return check.reader.operator


@functools.cache
def _notice_rules() -> dict:
    """Which notice kinds are about workspace-placed facts, and the rule each is heard by."""

    from agent_runtime.serve import ListKind

    return {ListKind.WORKSPACES: _hears_workspace, ListKind.REALMS: _hears_realm, ListKind.AGENTS: _hears_agent,
            ListKind.CALLS: _hears_calls}
