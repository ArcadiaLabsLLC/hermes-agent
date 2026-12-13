"""Resolve the current runtime's work authority on each call.

An owner is a workspace (``WorkScope(install, workspace_id)``); ``capabilities`` lists every
workspace with an office plus the default one and gives every workspace its own machine-local brain
(plan §4, ruling 2026-10-18), kept beside any bound repo brain (owner ruling 2026-11-02,
RT-WORK-WORKSPACE-BRAIN-KEPT: a workspace having its own brain is still valid).

The general todo (plan ``general-todo-2026-10-25.md`` §2.2): one more owner, the ``personal`` board —
the operator's machine-local brain under the namespace, never promoted to a remote
(RT-GENERAL-TODO-G1) — and ``list`` with ``kind: agent``, the rows assigned to one persona instance
across every board it can see, answered as a view over the same owners (RT-GENERAL-TODO-G2).
"""
from __future__ import annotations

from agent_runtime.chat_tools import authorize_call
from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, TIER_CONSOLE
from agent_runtime.devices import read_install_identity
from agent_runtime.install_roots import store_root

from agent_runtime.work.boards import assignee, listing, store, wire
from agent_runtime.chat_turn import MAX_PASSES
from agent_runtime.vocabulary import NotFound

from agent_runtime.work.boards.model import BOARD_KINDS, KIND_AGENT, KIND_PERSONAL, KIND_WORKSPACE, WorkScope, text
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.writer import OPERATOR

__layer__ = "lanes"
VERSION = 2
LIMITATIONS = ["Claims and write-backs land as git commits in Eternia Harness's own worktree; "
               "the operator's checkout sees them after a pull."]


def _lend_skills(scope, params, actor, *, context=None):
    """``runtime.work.lend_skills``: the row half of lending (the worker half is ``eternia.skills.lend``)."""
    from agent_runtime.chats import rejected_chat_skills

    return store.lend_skills(scope, params, actor, context=context, rejected=rejected_chat_skills)


#: The owner operations; each takes ``(scope, params, actor, *, context)``.
_WRITES = {"start": store.start, "edit": store.edit, "assign": store.assign, "claim": store.claim, "release": store.release,
           "set_status": store.set_status, "move": store.move, "answer": store.answer, "pull": store.pull, "done": store.done,
           "close": store.close, "create_brain": store.create_brain, "lend_skills": _lend_skills}
_READS = {"list": listing.list_work, "inspect": listing.inspect}
#: The operations that take ``observe: true`` — a read with no provisioning, promotion,
#: worktree sync or row write (RT-WORK-OBSERVATION-READ); advertised as ``capabilities.observe``.
OBSERVE_OPERATIONS = ("capabilities", "list", "inspect")


def work_request(operation, params, caller):
    if not authorize_call(TIER_CONSOLE, caller, method="runtime.work." + operation).ok:
        raise WorkRefused(Reason.DENIED)
    install = read_install_identity(store_root()).install_id
    if not install:
        raise WorkRefused(Reason.UNAVAILABLE)
    if operation == "capabilities":
        return _work_capabilities(install, observe=params.get("observe") is True)
    if operation != "context":
        _require_git()
    return _scoped_work_request(operation, params, caller, install)


def git_shipped():
    """Whether the git program's runner runs here: the phone ships ``agent_runtime.vocabulary.git_cmd`` pinned but its
    profile switches it off (``module_presence.runs_here``)."""
    from agent_runtime.install_roots import runs_here

    return runs_here("agent_runtime.vocabulary.git_cmd")


def _require_git():
    if not git_shipped():
        raise WorkRefused(Reason.GIT_UNAVAILABLE, "git is switched off in this bundle")


def workspace_ids():
    from agent_runtime.chat_turn import DEFAULT_WORKSPACE_ID
    from agent_runtime.office import OfficeStore

    return sorted({*OfficeStore().list_workspaces(), DEFAULT_WORKSPACE_ID})


def personal_scope(install):
    from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID

    return WorkScope(install, PERSONAL_BOARD_ID, KIND_PERSONAL)


def scopes(install):
    """Every Work owner on this install: one per workspace, then the personal board."""

    return [*(WorkScope(install, ws) for ws in workspace_ids()), personal_scope(install)]


def _label(scope):
    return "Personal" if scope.kind == KIND_PERSONAL else _workspace_label(scope.workspace_id)


def _workspace_label(workspace_id):
    from agent_runtime.store import WorkspaceStore

    try:
        return WorkspaceStore().get(workspace_id).name or workspace_id
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        return workspace_id


def _worded(remote, word):
    """A remote word replaces the tree's word; a local brain keeps its word and carries the remote's ``reason``."""
    if remote is None:
        return {"state": word}
    if remote["state"] == "present":
        return {**remote, "state": word}
    return remote


def _default_brain_state(workspace_id):
    """``capabilities.default_brain.<ws>``: ``{state, clone_url?, slot?, reason?, retry_after?}``.

    The tree's words (``present``: a live workspace brain; ``created``; ``unavailable``) and promotion's
    ``remote``, ``remote_pending_declare`` and ``remote_refused`` (``brain_remote.remote_state``, p10-work
    §2.5). ``absent`` and ``moved`` are retired with the move (RT-WORK-WORKSPACE-BRAIN-KEPT): a bound repo
    brain no longer takes the workspace brain's place.
    """
    from agent_runtime.work.boards.work_store.board import default_board
    from agent_runtime.work.boards.work_store.default_brain import ensure_default_brain
    from agent_runtime.work.boards.work_store.brain_remote import remote_state

    issued = wire._now().isoformat(timespec="seconds")
    try:
        if default_board(workspace_id) is not None:
            if git_shipped():
                ensure_default_brain(workspace_id, issued_at=issued)  # settles a staged declaration, adopts or folds; never promotes
            return _worded(remote_state(workspace_id), "present")
        _require_git()
        ensure_default_brain(workspace_id, issued_at=issued)
        return _worded(remote_state(workspace_id), "created")
    except WorkRefused as refusal:
        return {"state": "unavailable", "reason": refusal.reason.value}
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        return {"state": "unavailable", "reason": Reason.UNAVAILABLE.value}


def _observed_brain_state(workspace_id):
    """``capabilities{observe: true}.default_brain.<ws>``: the same words, read without acting.

    No creation, promotion or credential lookup. The lifecycle would create a missing workspace brain, so
    this read reports ``missing``.
    """
    from agent_runtime.work.boards.work_store.board import default_board
    from agent_runtime.work.boards.work_store.brain_remote import remote_state

    try:
        live = default_board(workspace_id) is not None
        return _worded(remote_state(workspace_id, include_offer=False), "present") if live else {"state": "missing"}
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        return {"state": "unavailable", "reason": Reason.UNAVAILABLE.value}


def _personal_board_state(*, observe):
    """``capabilities.personal_board``: ``present`` / ``created`` (``missing`` on an observe read) /
    ``unavailable``, with the same remote words as a workspace brain (RT-PERSONAL-BRAIN-PROMOTE: a remote
    only when the person asks — ``create_brain {promote: true}`` on the personal owner)."""
    from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID, default_board
    from agent_runtime.work.boards.work_store.default_brain import ensure_default_brain
    from agent_runtime.work.boards.work_store.brain_remote import remote_state

    try:
        if default_board(PERSONAL_BOARD_ID) is not None:
            return _worded(remote_state(PERSONAL_BOARD_ID, include_offer=not observe), "present")
        if observe:
            return {"state": "missing"}
        _require_git()
        ensure_default_brain(PERSONAL_BOARD_ID, issued_at=wire._now().isoformat(timespec="seconds"))
        return _worded(remote_state(PERSONAL_BOARD_ID), "created")
    except WorkRefused as refusal:
        return {"state": "unavailable", "reason": refusal.reason.value}
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        return {"state": "unavailable", "reason": Reason.UNAVAILABLE.value}


def _slot_brain_states(workspace_id):
    """``capabilities.slot_brains.<ws>``: ``{<slot>: checkout_remote.checkout_remote_state}`` for each Project
    checkout bound on this machine — what "Make this brain remote" would create and push, before the press
    (RT-SLOT-BRAIN-OFFER-NAMES-REPO-AND-BRANCH). A workspace whose slots cannot be read lists none."""
    from agent_runtime.work.boards.work_store.checkout_remote import checkout_remote_state
    from agent_runtime.work.boards.work_store.board import workspace_boards

    try:
        found = workspace_boards(workspace_id)
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        return {}
    return {board.slot: checkout_remote_state(board.checkout) for board in found
            if not board.is_default and board.bound_here and board.checkout is not None}


def _work_capabilities(install, *, observe=False):
    ids = workspace_ids()
    brain_state = _observed_brain_state if observe else _default_brain_state
    return {"version": VERSION, "install_id": install, "execution_identity_guard": True, "chat_scopes": True,
            "guarded_row_edits": True,
            "guarded_completion": True,
            "guarded_task_edits": True,
            # ``runtime.work.claim`` takes ``goal_mode: until_done`` and such a run takes at most this many
            # passes (RT-WORK-CLAIM-RUNS-UNTIL-DONE): the words the Launcher's "Keep going until done" waits for.
            "until_done_runs": True,
            "until_done_max_passes": MAX_PASSES,
            "observe": list(OBSERVE_OPERATIONS), "board_kinds": list(BOARD_KINDS),
            "owners": [scope.wire(_label(scope)) for scope in scopes(install)],
            "default_brain": {ws: brain_state(ws) for ws in ids},
            "personal_board": _personal_board_state(observe=observe),
            "slot_brains": {} if observe else {ws: _slot_brain_states(ws) for ws in ids},
            "limitations": list(LIMITATIONS)}


def _actor(caller):
    if caller.kind in (CALLER_STDIO_OWNER, CALLER_LOCAL_CONSOLE):
        return OPERATOR
    return f"device:{caller.device_id or caller.kind}"


def _scoped_work_request(operation, params, caller, install):
    if text(params.get("install_id")) != install:
        raise WorkRefused(Reason.OWNER_CHANGED)
    from agent_runtime.work.boards.context import resolve
    context = (resolve(params["conversation"], params.get("client_scope"), caller, install)
               if "conversation" in params else None)
    if operation == "context":
        if context is None:
            raise WorkRefused(Reason.INVALID)
        return {"version": VERSION, "install_id": install, **context.wire()}
    kind = params.get("kind")
    view = _KIND_VIEWS.get((kind, operation))
    if view is not None:
        return {"version": VERSION, "install_id": install, **view(params, context, install)}
    if kind is not None and kind not in (KIND_WORKSPACE, KIND_PERSONAL):
        raise WorkRefused(Reason.INVALID, "kind is workspace | personal (agent: list only)")
    owner = text(params.get("owner"))
    scope = next((found for found in scopes(install) if found.owner == owner), None)
    if scope is None:
        raise WorkRefused(Reason.OWNER_CHANGED)
    if kind is not None and kind != scope.kind:
        raise WorkRefused(Reason.INVALID, f"owner is a {scope.kind} board")
    if operation == "start" and context is not None and not context.can_start:
        raise WorkRefused(Reason.UNAVAILABLE)
    if operation in _WRITES:
        result = _WRITES[operation](scope, params, _actor(caller), context=context)
    else:
        result = _READS[operation](scope, params, context=context)
    return {"version": VERSION, "install_id": install, "owner": scope.owner, **result}


# ── the agent view (RT-GENERAL-TODO-G2) ─────────────────────────────────────


def _agent_reach(install, token):
    """``(tokens, scopes)`` for an agent view of ``token``.

    A persona INSTANCE sees its own workspace's boards and the personal board, and a row is its when
    the row is assigned to the instance or to its persona (``assignee: persona:<persona_id>`` means any
    of that persona's instances). An instance standing in no workspace sees the personal board only:
    every live agent is placed, and the runtime-global reach over every owner's boards went with the
    hidden copies (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT). A bare persona id (no instance
    of that id) still sees every owner here: it names the persona's instances wherever they stand.
    """
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.workspaces import effective_workspace_id

    try:
        instance = PersonaInstanceStore().get(token)
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        instance = None
    if instance is None:
        return frozenset({assignee.resolve_assignee(token).token}), scopes(install)
    tokens = frozenset({instance.id, *([instance.persona_id] if instance.persona_id else [])})
    workspace = effective_workspace_id(instance, active_workspace_id=None)
    # MUTATION: let ``workspace is None`` see every owner again and
    # test_an_instance_in_no_workspace_sees_only_the_personal_board reddens.
    visible = [scope for scope in scopes(install)
               if scope.kind == KIND_PERSONAL or (workspace is not None and scope.workspace_id == workspace)]
    return tokens, visible


def _agent_view(params, context, install):
    """``runtime.work.list`` with ``kind: agent``: one persona instance's rows across the boards it can see.

    A VIEW, never a note: each owner is read through the same ``listing.list_work`` (``observe`` and
    ``stale_ok`` honoured), filtered to the rows assigned to the agent. The assignee is
    ``params.assignee`` or, from an operator conversation, the instance it talks to. One owner that
    cannot be read is reported with its refusal reason, never dropped and never fatal to the rest.
    """

    assigned = params.get("assignee") or (context.assignee if context is not None else None)
    if not assigned:
        raise WorkRefused(Reason.INVALID, "an agent view names assignee: persona:<instance_id>")
    token = assignee._assignee_token(assigned)
    tokens, visible = _agent_reach(install, token)
    read = {key: value for key, value in params.items() if key not in ("assignee", "kind", "owner", "slot")}
    owners = []
    for scope in visible:
        entry = {"owner": scope.owner, "workspace_id": scope.workspace_id, "kind": scope.kind,
                 "label": _label(scope)}
        try:
            owners.append({**entry, **listing.list_work(scope, read, context=context, assignees=tokens)})
        except WorkRefused as refusal:
            owners.append({**entry, "boards": [], "refused": refusal.reason.value})
    return {"kind": KIND_AGENT, "assignee": f"persona:{token}", "assignees": sorted(tokens), "owners": owners,
            "read_at": wire._now().isoformat(timespec="seconds"),
            "stale": any(owner.get("stale") or "refused" in owner for owner in owners)}


#: ``(kind, operation)`` pairs answered as a VIEW over every owner instead of one owner's board.
_KIND_VIEWS = {(KIND_AGENT, "list"): _agent_view}
