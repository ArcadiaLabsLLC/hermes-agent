"""Resolve the current runtime's work authority on each call.

An owner is a workspace (``WorkScope(install, workspace_id)``); ``capabilities`` lists every
workspace with an office plus the default one and reports each workspace’s machine-local brain
(plan §4, ruling 2026-10-18), kept beside any bound repo brain (owner ruling 2026-11-02,
RT-WORK-WORKSPACE-BRAIN-KEPT: a workspace having its own brain is still valid).

The general todo (plan ``general-todo-2026-10-25.md`` §2.2): one more owner, the ``personal`` board —
the operator's machine-local brain under the namespace, never promoted to a remote
(RT-GENERAL-TODO-G1) — and ``list`` with ``kind: agent``, the rows assigned to one persona instance
across every board it can see, answered as a view over the same owners (RT-GENERAL-TODO-G2).
"""
from __future__ import annotations

import functools
from types import SimpleNamespace
from typing import Any

from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, CALLER_STDIO_OWNER, TIER_CONSOLE, authority_refusal
from agent_runtime.install_roots import read_install_identity
from agent_runtime.install_roots import store_root

from agent_runtime.work.boards import assignee, listing, store, wire
from agent_runtime.chat_settings import MAX_PASSES
from agent_runtime.vocabulary import NotFound

from agent_runtime.work.boards.model import (
    BOARD_KINDS, KIND_AGENT, KIND_PERSONAL, KIND_WORKSPACE, WorkScope, text)
from agent_runtime.work.boards.work_store.accounts_own import refuse_a_board_it_may_not_read
from agent_runtime.work.boards.work_store.board import workspace_ids
from agent_runtime.work.boards.work_store.reasons import Reason, WorkRefused
from agent_runtime.work.boards.work_store.worktrees import git_shipped
from agent_runtime.work.boards.work_store.writer import OPERATOR

__layer__ = "lanes"
VERSION = 2
LIMITATIONS = ["Claims and write-backs land as git commits in Eternia Harness's own worktree; "
               "the operator's checkout sees them after a pull."]


def _lend_skills(scope, params, actor, *, context=None):
    """``runtime.work.lend_skills``: the row half of lending (the worker half is ``eternia.skills.lend``)."""

    return store.lend_skills(scope, params, actor, context=context, check=functools.partial(_refuse_unloadable, scope.workspace_id))


def _refuse_unloadable(workspace_id: str, row: Any, skills: list[str]) -> None:
    """Refuses ``skills`` the row's agent could not load, as its run will (``persona_turn``); for a row nobody has yet,
    those that no agent of the workspace on this machine could."""

    from agent_runtime.agents import PersonaInstanceStore, agent_home, instance_runs_here
    from agent_runtime.chat_settings import rejected_chat_skills, skills_refusal

    named = row and (row.taken.persona_instance_id if row.taken else row.assignee and row.assignee.token)
    here = [agent for agent in PersonaInstanceStore().list_all() if instance_runs_here(agent.runtime_root)]
    agents = ([agent for agent in here if named and named in (agent.id, agent.persona_id)]
              or [agent for agent in here if agent.workspace_id == workspace_id] or here)
    answers = [rejected_chat_skills(skills, home) for home in {agent_home(agent.persona_id) for agent in agents} or {None}]
    if refused := {skill: why for skill, why in answers[0].items() if all(skill in answer for answer in answers)}:
        raise WorkRefused(Reason.SKILLS_NOT_LOADABLE, skills_refusal(refused), data={"rejected_skills": refused})


#: The owner operations; each takes ``(scope, params, actor, *, context)``.
_WRITES = {"start": store.start, "edit": store.edit, "assign": store.assign, "claim": store.claim, "release": store.release,
           "set_status": store.set_status, "move": store.move, "answer": store.answer, "pull": store.pull, "done": store.done,
           "close": store.close, "create_brain": store.create_brain, "lend_skills": _lend_skills,
           "unsent.retry": store.retry_unsent, "unsent.dismiss": store.dismiss_unsent}
def _list_work(scope, params, *, context=None):
    """``list`` with ``agent_runs``: the rows running against the workspace's lane cap ("4 of 4 running"), read now."""

    from agent_runtime.work.boards.work_store.engine import agent_runs

    return {**listing.list_work(scope, params, context=context), "agent_runs": agent_runs(scope.workspace_id)}


_READS = {"list": _list_work, "inspect": listing.inspect}
#: The operations that take ``observe: true`` — a read with no provisioning, promotion,
#: worktree sync or row write (RT-WORK-OBSERVATION-READ); advertised as ``capabilities.observe``.
OBSERVE_OPERATIONS = ("capabilities", "list", "inspect")


def conversation_targets(params, authority, *, reads=None):
    """``runtime.operator.conversation.targets``: *authority* is the serve's ``AuthorizedCaller``, asked here again;
    ``reads`` as :func:`work_request` takes it."""
    if authority_refusal(authority, method="runtime.operator.conversation.targets", tier=TIER_CONSOLE) is not None:
        raise WorkRefused(Reason.DENIED)
    caller = authority.caller
    install = read_install_identity(store_root()).install_id
    if not install:
        raise WorkRefused(Reason.UNAVAILABLE)
    _require_git()
    return _scoped_work_request("targets", params, caller, install, reads=reads)


def work_request(operation, params, authority, *, executor=None, sees=None, reads=None):
    """``runtime.work.<operation>``: *authority* is the serve's ``AuthorizedCaller``, asked here again first.
    ``executor`` is the serve's Work executor (a claim starts its turn on it); None with no serve behind the call.
    ``sees`` is a paired account's rule for running work (``running_work.rows_seen_by``): the board names it no other
    account's run. ``reads`` is its rule for workspaces (``account_fence.workspace_reader``): the board of one it may
    not read is not there for it."""
    from agent_runtime.work.boards.model import WORK_METHODS
    if operation not in WORK_METHODS:
        raise WorkRefused(Reason.INVALID)
    # MUTATION: skip this check and test_a_guarded_feature_refuses_a_call_with_no_serve_authority sees a task read
    # run with no authority.
    if authority_refusal(authority, method="runtime.work." + operation, tier=TIER_CONSOLE) is not None:
        raise WorkRefused(Reason.DENIED)
    caller = authority.caller
    install = read_install_identity(store_root()).install_id
    if not install:
        raise WorkRefused(Reason.UNAVAILABLE)
    if operation == "capabilities":
        return _work_capabilities(install, observe=params.get("observe") is True, reads=reads)
    if operation != "context":
        _require_git()
    return _scoped_work_request(operation, params, caller, install, executor=executor, sees=sees, reads=reads)


def _require_git():
    if not git_shipped():
        raise WorkRefused(Reason.GIT_UNAVAILABLE, "git is switched off in this bundle")


def personal_scope(install):
    from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID

    return WorkScope(install, PERSONAL_BOARD_ID, KIND_PERSONAL)


def scopes(install, reads=None):
    """Every Work owner on this install that ``reads`` admits: one per workspace, then the personal board."""

    every = [*(WorkScope(install, ws) for ws in workspace_ids()), personal_scope(install)]
    return every if reads is None else [scope for scope in every if reads(scope.workspace_id)]


def _personal_board_kept_back(reads) -> dict[str, Any]:
    """The field that says an answer over several boards leaves the personal one out, and why; none when it is in it."""
    from agent_runtime.work.boards.work_store.accounts_own import accounts_own_unavailable
    from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID

    return {} if reads is None or reads(PERSONAL_BOARD_ID) else {"personal_board": accounts_own_unavailable()}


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


def _brain_state(workspace_id, *, observe):
    """Discovery never creates, adopts, promotes or repairs a brain. ``can_join`` names the shared board a press
    would join (``observe=False``: and each task that would go there), ``may_be_short`` says that some of the tasks a
    board listed before it was let go of may be missing."""
    from agent_runtime.work.boards.work_store.board import default_board, declaration_state, read_binding
    from agent_runtime.work.boards.work_store.default_brain import brain_joined_here, join_offer
    from agent_runtime.work.boards.work_store.brain_remote import remote_state

    try:
        if default_board(workspace_id) is None and declaration_state(read_binding(workspace_id)) != "declared":
            if joined := brain_joined_here(workspace_id):
                return {"state": "remote", "clone_url": joined}
            if not observe:
                _require_git()
            state = {"state": "missing"}
        else:
            state = _worded(remote_state(workspace_id, include_offer=not observe), "present")
        if offer := join_offer(workspace_id, naming=not observe):
            state = {**state, "can_join": offer}
        short = ((read_binding(workspace_id) or {}).get("left_remote") or {}).get("may_be_short")
        return {**state, "may_be_short": True} if short else state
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


def _work_capabilities(install, *, observe=False, reads=None):
    ids = [ws for ws in workspace_ids() if reads is None or reads(ws)]
    from agent_runtime.work.boards.work_store.board import PERSONAL_BOARD_ID
    return {"version": VERSION, "install_id": install, "execution_identity_guard": True, "chat_scopes": True,
            "guarded_row_edits": True,
            "guarded_completion": True,
            "guarded_task_edits": True,
            # ``runtime.work.claim`` takes ``goal_mode: until_done`` and such a run takes at most this many
            # passes (RT-WORK-CLAIM-RUNS-UNTIL-DONE): the words the Launcher's "Keep going until done" waits for.
            "until_done_runs": True,
            "until_done_max_passes": MAX_PASSES,
            "observe": list(OBSERVE_OPERATIONS), "board_kinds": list(BOARD_KINDS),
            "owners": [scope.wire(_label(scope)) for scope in scopes(install, reads)],
            "default_brain": {ws: _brain_state(ws, observe=observe) for ws in ids},
            "passive_discovery": True,
            **(_personal_board_kept_back(reads)
               or {"personal_board": _brain_state(PERSONAL_BOARD_ID, observe=observe)}),
            "slot_brains": {} if observe else {ws: _slot_brain_states(ws) for ws in ids},
            "limitations": list(LIMITATIONS)}


def _actor(caller):
    if caller.kind in (CALLER_STDIO_OWNER, CALLER_LOCAL_CONSOLE):
        return OPERATOR
    return f"device:{caller.device_id or caller.computer_id or caller.kind}"


def _scoped_work_request(operation, params, caller, install, *, executor=None, sees=None, reads=None):
    if any(key.startswith("_") for key in params):
        raise WorkRefused(Reason.INVALID)
    if text(params.get("install_id")) != install:
        raise WorkRefused(Reason.OWNER_CHANGED)
    from agent_runtime.work.boards.context import resolve
    context = (resolve(params["conversation"], params.get("client_scope"), caller, install)
               if "conversation" in params else None)
    if operation == "context":
        if context is None:
            raise WorkRefused(Reason.INVALID)
        return {"version": VERSION, "install_id": install, **context.wire()}
    from agent_runtime.work.boards.work_store.models import fingerprint
    from agent_runtime.work.boards.run_targets import current_runs

    principal = fingerprint([install, _actor(caller), params.get("client_scope"), params.get("conversation")])
    params = {**params, "_principal": principal, "_actor": _actor(caller), "_runs": functools.partial(current_runs, sees=sees),
              "_turns": row_turns(executor), "_reads": reads}
    kind = params.get("kind")
    view = _KIND_VIEWS.get((kind, operation))
    if view is not None:
        return {"version": VERSION, "install_id": install, **view(params, context, install, reads)}
    if kind is not None and kind not in (KIND_WORKSPACE, KIND_PERSONAL):
        raise WorkRefused(Reason.INVALID, "kind is workspace | personal (agent: list only)")
    owner = text(params.get("owner"))
    scope = next((found for found in scopes(install) if found.owner == owner), None)
    refuse_a_board_it_may_not_read(scope, reads)
    if kind is not None and kind != scope.kind:
        raise WorkRefused(Reason.INVALID, f"owner is a {scope.kind} board")
    if operation in _WRITES and "history_month" in params:
        raise WorkRefused(Reason.ROW_ARCHIVED)
    result = _owner_result(operation, scope, params, caller, context, reads)
    if "_affected" in params:
        result["affected"] = params["_affected"]
    return {"version": VERSION, "install_id": install, "owner": scope.owner, **result}


def _owner_result(operation, scope, params, caller, context, reads=None):
    from agent_runtime.work.boards.copy_spec import copy_spec
    from agent_runtime.work.boards.links import links
    from agent_runtime.work.boards.targets import route, targets

    if operation == "start" and (context or "target_id" in params):
        params = route(scope, params, caller, context)
    if operation in _WRITES:
        return _WRITES[operation](scope, params, _actor(caller), context=context)
    if operation in _READS:
        return _READS[operation](scope, params, context=context)
    actions = {"targets": lambda: targets(scope, params, caller, context),
               "copy_spec": lambda: copy_spec(scope, params)}
    if operation in actions:
        return actions[operation]()
    return {**links(operation, scope, params, scopes(scope.install, reads), _label), **_personal_board_kept_back(reads)}


# ── the agent view (RT-GENERAL-TODO-G2) ─────────────────────────────────────


def _agent_reach(install, token, reads=None):
    """``(tokens, scopes)`` for an agent view of ``token``, among those ``reads`` admits.

    A persona INSTANCE sees its own workspace's boards and the personal board, and a row is its when
    the row is assigned to the instance or to its persona (``assignee: persona:<persona_id>`` means any
    of that persona's instances). An instance standing in no workspace sees the personal board only:
    every live agent is placed, and the runtime-global reach over every owner's boards went with the
    hidden copies (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT). A bare persona id (no instance
    of that id) still sees every owner here: it names the persona's instances wherever they stand.
    """
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.agents import effective_workspace_id

    try:
        instance = PersonaInstanceStore().get(token)
    except (NotFound, FileNotFoundError, KeyError, ValueError, OSError):
        instance = None
    if instance is None:
        return frozenset({assignee.resolve_assignee(token, reads).token}), scopes(install, reads)
    assignee.resolve_assignee(token, reads)
    tokens = frozenset({instance.id, *([instance.persona_id] if instance.persona_id else [])})
    workspace = effective_workspace_id(instance, active_workspace_id=None)
    # MUTATION: let ``workspace is None`` see every owner again and
    # test_an_instance_in_no_workspace_sees_only_the_personal_board reddens.
    visible = [scope for scope in scopes(install, reads)
               if scope.kind == KIND_PERSONAL or (workspace is not None and scope.workspace_id == workspace)]
    return tokens, visible


def _agent_view(params, context, install, reads=None):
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
    tokens, visible = _agent_reach(install, token, reads)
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
            "read_at": wire._now().isoformat(timespec="seconds"), **_personal_board_kept_back(reads),
            "times_pending": any(owner.get("times_pending") for owner in owners),
            "stale": any(owner.get("stale") or "refused" in owner for owner in owners)}


#: ``(kind, operation)`` pairs answered as a VIEW over every owner instead of one owner's board.
_KIND_VIEWS = {(KIND_AGENT, "list"): _agent_view}


def row_turns(executor: Any) -> Any:
    """The row-turn functions (``work_store.engine``) bound to the serve's executor, handed to the board store
    (which sits below them); None with no serve behind the call, and a claim then refuses ``door_unbound``."""

    if executor is None:
        return None
    from agent_runtime.work.boards.batch.lane_git import lane_site
    from agent_runtime.work.boards.work_store.engine import claimant, start_refusal, start_row_turn

    def start(workspace_id: str, row: Any, writer: Any, **kwargs: Any) -> Any:
        # A batch lane's turn works in its branch's worktree, cut beside the slot's clone (owner ruling 2026-12-21).
        branch = row.taken.branch if row.taken else None
        workdir = str(lane_site(workspace_id, row.ref.slot, branch)) if branch else None
        return start_row_turn(executor, workspace_id, row, writer, workdir=workdir, **kwargs)

    return SimpleNamespace(claimant=claimant, refusal=functools.partial(start_refusal, executor), start=start)
