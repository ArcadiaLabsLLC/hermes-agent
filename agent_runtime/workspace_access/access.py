"""Who may read or change a workspace or a realm: THE account access rule, the one every surface asks.

Owner ruling 2026-12-18 (row ``RT-PKG-A-READ-ABOUT-A-WORKSPACE-ANSWERS-ONLY-WHAT-THE-ASKING-ACCOUNT-MAY-SEE``),
which merged the two rules that disagreed here (``account_workspaces`` for discussions, ``project_permitted``
for agent files and flow charts):

* A **local** workspace (no realm, or a realm with no server) is readable by this install's operator and by
  every authenticated account paired to this install. No account owns it, so only the operator changes it
  (owner ruling 2026-12-18, row ``RT-PKG-ONLY-THIS-COMPUTERS-OPERATOR-CHANGES-A-WORKSPACE-NO-ACCOUNT-OWNS``): an
  account's write to it is :attr:`Access.DENIED`, answered exactly as a missing workspace is, archived or not. A
  thing placed in no workspace, or in one since deleted, is in a local workspace's place: every paired account
  reads it, only the operator changes it.
* A **paired device counts as the owner's** for what a call changes locally, whatever its account (owner ruling
  2026-12-21, row ``RT-PKG-A-PAIRED-ACCOUNT-CHANGES-NO-LOCAL-AGENTS-MODEL-PROFILE-SKILLS-OR-PERMISSIONS``; it
  replaces the ruling above for paired devices): the calls that change a workspace, a realm, the map or an agent
  (``rpc_methods/account_fence.py::changes``) ask this rule about a realm with a server only. Agent files, flow
  charts and a discussion member's saved default ask it whole: in a local workspace they stay the operator's.
* An **archived** workspace stays readable to those callers; a write to it is :attr:`Access.ARCHIVED`
  (``workspace_archived``), for the operator too. ARCHIVED is answered only to a caller that may read the
  workspace, so it never tells a stranger the workspace exists.
* A **realm-backed** workspace (its realm has a server) enforces live membership and revocation: the account's
  realm sync credential asks the backend (``pull`` to read, ``publish`` to write or to run). In a shared realm read
  only means read only (owner ruling 2026-12-18, row
  ``RT-PKG-A-REALM-MEMBER-WHO-MAY-ONLY-PULL-STARTS-NO-DISCUSSION-RUN-ON-THE-REALMS-AGENTS``): a member who may only
  pull reads its discussions but places none and starts or commands no run (:attr:`Intent.RUN`). The answer is
  :attr:`Access.ALLOWED`, :attr:`Access.DENIED` or :attr:`Access.UNKNOWN` (the backend could not be asked), and
  UNKNOWN is never folded into DENIED: a list says it is incomplete, a single read says membership is
  unavailable. With no usable credential there is nobody to ask: :attr:`Access.UNPROVEN`, which a single read
  answers as DENIED and a list as incomplete.
* This namespace's **own account** (:attr:`AccessReader.own`) needs no asking: what this computer holds is that
  account's, so its phone and its other computers reach every workspace and realm here as its console does (owner
  ruling 2026-12-21: a phone and a desktop reach a namespace by the same path). Changing what no account owns stays
  the operator's. To run or change in a server realm it needs ``publish`` as any member does: the backend's answer,
  or, where the backend cannot be asked, the one this computer's Eternia handed over
  (``realm_membership.known_rights``). With neither, a run is :attr:`Access.UNKNOWN` and a change is made.
* A workspace in an **archived realm**, and the archived realm itself, stay the unscoped operator's and the own
  account's.
* Chats and discussions keep their own owner rule for their RECORDS (``chats.owner_admits``); this rule is
  only about the workspace they sit in, asked with the operation's :class:`Intent`: READ to read, RUN to place a
  discussion record or start or command a run (the workspace's agents set working), WRITE to change the
  workspace's own content. RUN is READ in a workspace no account owns (every paired account starts runs in a local
  instance) and WRITE's membership in a server realm (``publish``); an archived workspace refuses it as a write.

A **reader** carries three facts (:class:`AccessReader`): ``operator``, a fact about the caller's authenticated
connection (this computer's own console or pipe; never a paired device, never a parameter), and ``scope``, the
account it names (``None`` for none), and ``own``, whether that account is proven to be the one this namespace
belongs to (``devices.on_own_account``, never the call's say). The operator naming no account is :attr:`AccessReader.unbounded`: it
reads and changes every workspace. Naming an account, it answers by that account, as any account does, and
keeps one power of its own: it changes what no account owns (revision 24). ``chat_history.ArtifactReader`` is the
reader the serve builds (``rpc_methods/artifact_readers.py::artifact_reader``); this install's own code (the
CLI) passes :data:`OPERATOR` from its own entry. A reader that is neither the operator nor scoped may read
nothing.

:class:`AccessCheck` holds one operation's answers, so each realm's membership is asked at most once per
operation, however many workspaces it reads.
"""

from __future__ import annotations

__layer__ = "stores"

import logging
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from typing import Any

from agent_runtime.install_roots import safe_path_token

__all__ = [
    "OPERATOR",
    "Access",
    "AccessCheck",
    "AccessReader",
    "AccountWorkspace",
    "Intent",
    "Readable",
    "WorkspaceAccessUnknown",
    "account_workspace_list",
    "account_workspaces",
    "add_answer_listener",
]

logger = logging.getLogger(__name__)


class Access(StrEnum):
    """One answer of the rule about one workspace or realm."""

    ALLOWED = "allowed"
    #: The caller may not: answered exactly as :attr:`MISSING` is, so a stranger cannot tell the two apart.
    DENIED = "denied"
    #: Membership could not be checked (the backend unreachable, a store unreadable): never DENIED.
    UNKNOWN = "unknown"
    #: No credential here can ask the backend about this account: refused as :attr:`DENIED` is, but a list that left
    #: it out is not complete.
    UNPROVEN = "unproven"
    #: A write to an archived workspace, answered only to a caller that may read it.
    ARCHIVED = "archived"
    MISSING = "missing"

    @property
    def unasked(self) -> bool:
        """The membership was never answered, so a list that leaves the thing out may not say it is complete."""

        # MUTATION: drop UNPROVEN and test_paired_account_reads' list with no credential says it is complete.
        return self in (Access.UNKNOWN, Access.UNPROVEN)


class Intent(StrEnum):
    """What an operation does in the workspace it asks about."""

    READ = "read"
    #: Place a discussion record, start or command a run: the realm member's ``publish`` in a server realm; in a
    #: workspace no account owns, every reader's who may read it.
    RUN = "run"
    #: Change the workspace's own content: ``publish`` in a server realm; the operator's alone where no account owns.
    WRITE = "write"


class WorkspaceAccessUnknown(LookupError):
    """A listing met a workspace whose membership could not be checked."""


@dataclass(frozen=True, slots=True)
class AccessReader:
    """Who asks: the account it names (*scope*), whether its connection is this computer's operator, and whether that
    account is proven to be this namespace's *own*."""

    scope: str | None
    operator: bool
    own: bool = False

    @property
    def unbounded(self) -> bool:
        """The operator naming no account: every workspace, realm and chat is its to read."""

        return self.operator and not self.scope


OPERATOR = AccessReader(None, True)


@dataclass(frozen=True, slots=True)
class Readable:
    """What one reader may read of one kind (workspaces, or realms): ``ids`` (``None`` for the operator: every one)
    and whether any answer was never given (:attr:`Access.unasked`; a list built from ``ids`` is then incomplete). For workspaces,
    ``hidden`` holds the existing ones it may not read (one whose record cannot be read too) and ``homeless`` says whether it reads a thing placed in no
    workspace, or in one since deleted (:meth:`AccessCheck.placed`)."""

    ids: frozenset[str] | None
    unknown: bool
    hidden: frozenset[str] = frozenset()
    homeless: bool = False

    def admits(self, workspace_id: Any) -> bool:
        """Whether the reader reads this workspace, or a thing (agent, board) placed in it."""

        if self.ids is None or workspace_id in self.ids:
            return True
        # A record that cannot be read is hidden by its file's name.
        return self.homeless and self.hidden.isdisjoint((workspace_id, safe_path_token(workspace_id)))


def _not_found(exc: BaseException) -> bool:
    from agent_runtime.vocabulary import NotFound

    return isinstance(exc, (FileNotFoundError, KeyError, NotFound))


_UNREADABLE = object()


class AccessCheck:
    """One operation's answers for one reader and :class:`Intent`."""

    def __init__(self, reader: Any, *, intent: Intent = Intent.READ):
        self.reader, self.intent = reader, intent
        #: Any intent but READ needs the realm's ``publish`` and is refused by an archived workspace.
        self.write = intent is not Intent.READ
        self._membership: dict[tuple[str, bool], Access] = {}
        self._realms: dict[str, Any] = {}
        self._readable: Readable | None = None

    def again(self) -> AccessCheck:
        """A check that asks everything anew but the memberships that could not be asked."""

        check = AccessCheck(self.reader, intent=self.intent)
        check._membership.update({key: answer for key, answer in self._membership.items() if answer.unasked})
        return check

    def workspace(self, workspace: Any) -> Access:
        """The rule for one workspace, given by id or as the stored workspace."""

        if isinstance(workspace, str):
            from agent_runtime.store import WorkspaceStore

            try:
                workspace = WorkspaceStore().get(workspace)
            except Exception as exc:  # a store that would not read is not an absent workspace
                return Access.MISSING if _not_found(exc) else Access.UNKNOWN
        if workspace is None:
            return Access.MISSING
        archived = bool(getattr(workspace, "archived", False))
        if not self.reader.unbounded:
            # MUTATION: return ALLOWED here and test_workspace_access_rule's member matrix reddens.
            # MUTATION: drop the own arm and test_paired_account_reads' phone loses the shared workspace.
            answer = self._own if self.reader.own else self._scoped
            read = answer(workspace, write=self.write and not archived)
            if read is not Access.ALLOWED:
                return read
            # MUTATION: drop this arm and test_workspace_access_rule's account writes a local workspace.
            # MUTATION: ask ``self.write`` here and test_workspace_access_rule's account runs nothing locally.
            if self.intent is Intent.WRITE and not self.reader.operator and self._owned_by_no_account(workspace):
                return Access.DENIED
        # MUTATION: drop this arm and test_workspace_access_rule's archived write is answered allowed.
        if self.write and archived:
            return Access.ARCHIVED
        return Access.ALLOWED

    def realm(self, realm: Any) -> Access:
        """The rule for one realm, given by id or as the stored realm: readable to whoever may read the
        workspaces it holds, by the same membership decision."""

        if isinstance(realm, str):
            realm = self._realm(realm)
            if realm is None:
                return Access.MISSING
            if realm is _UNREADABLE:
                return Access.UNKNOWN
        if self.reader.unbounded:
            return Access.ALLOWED
        if self.reader.own:
            return self._own_publishes(realm) if self.write and realm.server_id else Access.ALLOWED
        if not self.reader.scope or realm.archived:
            return Access.DENIED
        return self._member(realm, write=self.write)

    def rekey_history(self) -> bool:
        """Whether this reader sees a realm's raw re-key history (``rekeyed_from``, the old workspace ids a re-key
        replaced): this computer's operator alone, on ``runtime.realm.get`` and ``runtime.realm.list`` alike. A
        paired device resolves its own old ids through the resource-checked ``runtime.realm.*_rekeys.resolve``."""

        # MUTATION: answer True and test_persisted_leave_restart_rejoin_and_repeat's phone reads it.
        return self.reader.operator

    def instance(self, seat: Any) -> Access:
        """The rule for one agent: its workspace's answer (``None``: no such agent), as :meth:`placed` answers it."""

        return Access.MISSING if seat is None else self.placed(getattr(seat, "workspace_id", None))

    def placed(self, workspace_id: str | None) -> Access:
        """The rule for a thing placed in a workspace (an agent, a board): that workspace's answer. Placed in none,
        or in one since deleted, it is in no server realm: like a local workspace's, every account reads it and
        only the operator changes it."""

        answer = self.workspace(workspace_id) if workspace_id else Access.MISSING
        if answer is Access.MISSING:
            if self.reader.operator:
                return Access.ALLOWED
            # MUTATION: answer DENIED to an account here and test_read_accounts' member never reads an unplaced agent.
            return Access.ALLOWED if self.reader.scope and self.intent is not Intent.WRITE else Access.DENIED
        return answer

    def readable(self) -> Readable:
        """Every workspace this reader may read (archived ones too), with whether any was unknown."""

        if self.reader.unbounded:
            return Readable(None, False)
        if self._readable is None:
            from agent_runtime.store import WorkspaceStore

            try:
                workspaces, unreadable = WorkspaceStore().scan_all()
                self._load_realms()
            except Exception:
                return Readable(frozenset(), True)
            # MUTATION: leave the unreadable out and test_a_broken_record's stranger reads that workspace's agent.
            self._readable = _readable({**dict.fromkeys(unreadable, Access.UNKNOWN),
                                        **{item.id: self.workspace(item) for item in workspaces}},
                                       homeless=self.placed(None) is Access.ALLOWED)
        return self._readable

    def readable_realms(self) -> Readable:
        """Every realm this reader may read, with whether any was unknown."""

        if self.reader.unbounded:
            return Readable(None, False)
        try:
            unreadable = self._load_realms()
        except Exception:
            return Readable(frozenset(), True)
        return _readable({**dict.fromkeys(unreadable, Access.UNKNOWN),
                          **{key: self.realm(realm) for key, realm in self._realms.items() if realm is not _UNREADABLE}})

    def _load_realms(self) -> list[str]:
        """Read every realm once; answers the file names of those that cannot be read."""
        from agent_runtime.store import RealmStore

        realms, unreadable = RealmStore().scan_all()
        self._realms.update({realm.id: realm for realm in realms})
        return unreadable

    def _owned_by_no_account(self, workspace: Any) -> bool:
        """No account owns the workspace: it sits in no realm, or in one with no server (asked once the realm read)."""

        realm = self._realm(workspace.realm_id) if workspace.realm_id else None
        return realm is None or (realm is not _UNREADABLE and not realm.server_id)

    def _own(self, workspace: Any, *, write: bool) -> Access:
        """The namespace's own account reads all this computer holds, unasked; running and changing in a server realm
        take its right to publish there (:meth:`_own_publishes`)."""

        if not write or self._owned_by_no_account(workspace):
            return Access.ALLOWED
        realm = self._realm(workspace.realm_id)
        return Access.UNKNOWN if realm is _UNREADABLE else self._own_publishes(realm)

    def _own_publishes(self, realm: Any) -> Access:
        """The backend's answer; where it cannot be asked, what this computer's Eternia last said it was; where nobody
        has said, a run waits (:attr:`Access.UNKNOWN`) and a change is made, as it was before the right was handed
        over: the backend still refuses to publish it."""

        answer = self._member(realm, write=True)
        # MUTATION: ask what is known first and test_known_rights' real answer loses to it.
        if not answer.unasked:
            return answer
        from agent_runtime.realm_membership import known_publish_right

        known = known_publish_right(self.reader.scope, realm.id)
        if known is None:
            # MUTATION: answer ALLOWED for a run too and test_known_rights' unsaid right starts a discussion.
            return Access.UNKNOWN if self.intent is Intent.RUN else Access.ALLOWED
        return Access.ALLOWED if known else Access.DENIED

    def _scoped(self, workspace: Any, *, write: bool) -> Access:
        if not self.reader.scope:
            return Access.DENIED
        if not workspace.realm_id:
            return Access.ALLOWED
        realm = self._realm(workspace.realm_id)
        if realm is _UNREADABLE:
            return Access.UNKNOWN
        if realm is None or not _holds(realm, workspace):
            return Access.DENIED
        return self._member(realm, write=write)

    def _realm(self, realm_id: str) -> Any:
        if realm_id not in self._realms:
            from agent_runtime.store import RealmStore

            try:
                self._realms[realm_id] = RealmStore().get(realm_id)
            except Exception as exc:
                self._realms[realm_id] = None if _not_found(exc) else _UNREADABLE
        return self._realms[realm_id]

    def _member(self, realm: Any, *, write: bool) -> Access:
        key = (realm.id, write)
        if key not in self._membership:
            self._membership[key] = _membership(realm, self.reader.scope, write=write, own=self.reader.own)
        return self._membership[key]


def _readable(answers: dict[str, Access], *, homeless: bool = False) -> Readable:
    allowed = frozenset(key for key, answer in answers.items() if answer is Access.ALLOWED)
    return Readable(allowed, any(answer.unasked for answer in answers.values()),
                    frozenset(answers) - allowed, homeless)


def _holds(realm: Any, workspace: Any) -> bool:
    """The realm still holds the workspace: not archived, listed, not deleted from it."""

    return (not realm.archived and workspace.realm_id == realm.id and workspace.id in realm.workspace_ids
            and workspace.id not in realm.deleted_workspace_ids)


def _membership(realm: Any, scope: str, *, write: bool, own: bool = False) -> Access:
    """Revocation, then the realm's server: a local realm admits every account; a server realm asks the
    backend with the credential bound to *scope* (``pull`` / ``publish``). A mark that only says the git host is
    gone took nothing from the member, so it does not stop this namespace's *own* account."""

    from agent_runtime.realm_kit import RealmSyncError, read_realm_revocation
    from agent_runtime.realm_membership import load_realm_sync_credential, select_membership_provider

    try:
        mark = read_realm_revocation(realm.id)
        if mark is not None and not (own and mark["host_state"]):
            return Access.DENIED
        if not realm.server_id:
            return Access.ALLOWED
        try:
            credential = load_realm_sync_credential(expected_scope=scope)
            provider = select_membership_provider(realm, credential)
        except RealmSyncError as exc:
            # A credential another account's sign-in put here: no membership to prove. None, or one for another
            # realm: nobody to ask.
            return Access.DENIED if exc.safe_details.get("bound_to") == "another_account" else Access.UNPROVEN
        decision = provider.authorize(realm, "publish" if write else "pull")
    except Exception:
        return Access.UNKNOWN
    # MUTATION: answer DENIED here and test_workspace_access_rule's unreachable backend reads as denied.
    # ``sync_auth_failed``: the credential is another realm's or expired, so the backend was not asked.
    answer = Access.ALLOWED if decision.allowed else {
        "sync_remote_unreachable": Access.UNKNOWN, "sync_auth_failed": Access.UNPROVEN}.get(
        getattr(decision, "code", None), Access.DENIED)
    if not answer.unasked:
        for listener in tuple(_ANSWER_LISTENERS):
            listener()
    return answer


#: Told each time the backend answered a membership ask: what waited for an answer may be asked about again.
_ANSWER_LISTENERS: list[Callable[[], None]] = []


def add_answer_listener(listener: Callable[[], None]) -> None:
    """Adding the same listener twice keeps one. It runs on the asker's thread, so it only notes or hands on."""

    if listener not in _ANSWER_LISTENERS:
        _ANSWER_LISTENERS.append(listener)


@dataclass(frozen=True, slots=True)
class AccountWorkspace:
    """The local identity reviewed by the live workspace membership check."""

    id: str
    name: str
    archived: bool
    created_at: object
    realm_id: str | None
    server_id: str | None

    def current(self, *, write):
        """Check local adoption and revocation under the writer without a network request."""
        from agent_runtime.store import WorkspaceStore, RealmStore
        from agent_runtime.realm_kit import read_realm_revocation

        try:
            live = WorkspaceStore().get(self.id)
            if live.id != self.id or live.created_at != self.created_at or live.realm_id != self.realm_id:
                return False
            if write and live.archived:
                return False
            if self.realm_id is None:
                return True
            realm = RealmStore().get(self.realm_id)
            return (realm.server_id == self.server_id and _holds(realm, live)
                    and read_realm_revocation(realm.id) is None)
        except Exception:
            return False


def account_workspaces(reader, *, intent=Intent.READ, workspace_id=None):
    """The workspaces *reader* may read, run in or change (*intent*), by id; archived rows are kept (their writer
    refuses ``workspace_archived``). Raises :class:`WorkspaceAccessUnknown` when any asked workspace's
    membership could not be checked."""
    from agent_runtime.store import RealmStore, WorkspaceStore

    check = AccessCheck(reader, intent=intent)
    if workspace_id is None:
        candidates = WorkspaceStore().list_all(include_archived=True)
        check._realms.update({realm.id: realm for realm in RealmStore().list_all(include_archived=True)})
    else:
        try:
            candidates = [WorkspaceStore().get(workspace_id)]
        except Exception as exc:
            if _not_found(exc):
                return {}
            raise WorkspaceAccessUnknown(workspace_id) from exc
    allowed, answers = _allowed_among(check, candidates)
    if Access.UNKNOWN in answers:
        # MUTATION: drop this raise and test_workspace_access_rule's unknown listing is silently short.
        raise WorkspaceAccessUnknown(workspace_id or "*")
    return allowed


def account_workspace_list(reader) -> tuple[dict[str, AccountWorkspace], bool, frozenset[str]]:
    """For a list a person reads: the workspaces *reader* may read, by id, and whether that is all of them. One whose
    membership was not answered, or whose record cannot be read, is left out and never named to the reader. Third, for
    this side alone: the ids of those nobody could check (for a record that cannot be read, its file's name)."""
    from agent_runtime.store import WorkspaceStore

    # A realm is read as its first workspace asks for it, so a damaged realm record costs only its own workspaces.
    candidates, unreadable = WorkspaceStore().scan_all()
    for name in unreadable:
        _log_unreadable(name)
    allowed, answers = _allowed_among(AccessCheck(reader), candidates)
    # MUTATION: answer True here and test_read_accounts' discussions list says it is complete without the team's.
    complete = not unreadable and not any(answer.unasked for answer in answers)
    unknown = (item.id for item, answer in zip(candidates, answers, strict=True) if answer is Access.UNKNOWN)
    return allowed, complete, frozenset((*unreadable, *unknown))


@cache
def _log_unreadable(name: str) -> None:
    """Once per record: a list is read many times."""
    logger.warning("workspace record %s cannot be read; lists leave it out", name)


def _allowed_among(check: AccessCheck, candidates) -> tuple[dict[str, AccountWorkspace], list[Access]]:
    """The *candidates* the rule admits, by id, and its answer about each one."""

    allowed, answers = {}, []
    for workspace in candidates:
        answer = check.workspace(workspace)
        answers.append(answer)
        if answer in (Access.ALLOWED, Access.ARCHIVED):
            realm = check._realm(workspace.realm_id) if workspace.realm_id else None
            server = None if realm is None or realm is _UNREADABLE else realm.server_id
            allowed[workspace.id] = AccountWorkspace(workspace.id, workspace.name, workspace.archived,
                                                     workspace.created_at, workspace.realm_id, server)
    return allowed, answers
