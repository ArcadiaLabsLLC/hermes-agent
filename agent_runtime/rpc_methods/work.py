"""``runtime.work.cancel`` — Stop as a direct method (OWNER call 3);
``runtime.work.background.promote`` — Send to background (RT-LONG-TOOL-CALLS-BACKGROUND).

**These two act on what is RUNNING NOW, not on board tasks** (RT-WORK-WORD-MEANS-TASKS-AND-RUNNING-THINGS,
owner 2026-11-12: "Task" for a board item, "Running now" for what is executing). They share the
``runtime.work.`` prefix with the Task methods (``agent_runtime/rpc_methods/work_tasks.py``: ``runtime.work.list``,
``.claim``, ``.done`` … — rows of a workspace board) only by history. Their ``work_id`` is a running-now
id (``<kind>:<id>`` from the ``running_work`` projection — ``terminal:``, ``delegation:``,
``chat_turn:``, ``tool_call:``); a Task is named by ``(slot, ID)``. The id spaces are disjoint and each
method takes only its own kind, so the words in every message below say "running".

Plan ``docs/agent-runtime-harness/archive/build-running-work-2026-10-04.md`` §7. Cancel is the
SAME decision the argv verb reaches (``harness work cancel``): ``running_work.stop_running``, behind the
``issued_at`` replay guard both doors share (``running_work.target_work_row``) — a command
issued before this work started cannot have been aimed at it. ``console`` tier.
"""

import functools

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve_methods import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, defer_answer, defer_read, err, ok
from agent_runtime.serve_methods import method
from agent_runtime.rpc_methods.account_fence import on_this_account

__layer__ = "lanes"

#: The owning lane accepted cancellation; its payload retains the exact outcome
#: (including asynchronous requests and dispatches that had already finished).
_CANCEL_ACCEPTED = frozenset({"ok", "cancelled", "cancel_requested"})


#: A refused Stop: ``code`` -> (error, message).
_REFUSALS = {
    "not_found": (ERR_NOT_FOUND, "Nothing running now has that id (a task id is not a running-now id)."),
    "stale_revision": (ERR_CONFLICT, "Issued before this work started; superseded."),
}


def _work_id(rid, params):
    work_id = params.get("work_id")
    if not isinstance(work_id, str) or not work_id.strip():
        return None, err(rid, ERR_INVALID_PARAMS, "work_id is required.", {"reason": "invalid_request"})
    return work_id, None


def seen_by(context):
    """A running row as a paired account may see it, or None: the rows of the chats its chat list would show it, a
    schedule's run without its name unless it is this account's. None in its place for this computer's own console,
    which sees every row whole."""
    from agent_runtime.chats import account_reads_chat
    from agent_runtime.running_work import KIND_SCHEDULED_TURN, unnamed_scheduled_run

    principal = context.principal if context is not None else None
    if principal is None:
        return None
    # One answer per chat and per call.
    reads = functools.cache(lambda session: account_reads_chat(session, principal.client_scope))
    own = functools.cache(lambda: on_this_account(context))

    def seen(row):
        if not reads((row.get("owner") or {}).get("session_id") or ""):
            return None
        # MUTATION: answer the row and test_what_is_the_accounts_own's other account reads the schedule's name in it.
        return row if row.get("kind") != KIND_SCHEDULED_TURN or own() else unnamed_scheduled_run(row)

    return seen


def _hidden(rid, context, work_id):
    """The refusal of a row the caller's account may not see, as of one that is not there; None when it may."""
    from agent_runtime.running_work import KIND_SCHEDULED_TURN, ended_on_the_owner, find_work_row
    from agent_runtime.work import accounts_own_refusal

    if work_id.partition(":")[0] == KIND_SCHEDULED_TURN and not on_this_account(context):
        raise accounts_own_refusal()
    # MUTATION: answer None and a paired device stops another account's reply by its id.
    if (sees := seen_by(context)) is None or ((row := find_work_row(work_id)) is not None and sees(row)):
        return None
    if row is None and ended_on_the_owner(work_id, sees) is not None:
        return None
    return _refused_target(rid, {"code": "not_found", "work_id": work_id})


def _refused_target(rid, result):
    code = result["code"]
    error, message = _REFUSALS[code]
    data = {"reason": code, "work_id": result["work_id"]}
    if code == "stale_revision":
        data["started_at"] = result.get("started_at")
    return err(rid, error, message, data)


@method("runtime.work.cancel", tier=TIER_CONSOLE)
def _runtime_work_cancel(rid, params, context=None):
    params = params or {}
    work_id, refusal = _work_id(rid, params)
    if refusal is not None:
        return refusal
    # Off the reader thread: it asks the chat process, and every later frame of this connection would wait too.
    # MUTATION: call ``_cancel`` here and test_an_answer_and_a_stop_wait_for_nobodys_work reddens.
    return defer_answer(rid, "runtime.work.cancel", context, lambda: _cancel(rid, params, context, work_id))


def _cancel(rid, params, context, work_id):
    from agent_runtime.running_work import stop_running

    if (hidden := _hidden(rid, context, work_id)) is not None:
        return hidden
    result = stop_running(work_id, issued_at=str(params.get("issued_at") or ""),
                          reason=str(params.get("reason") or "operator_cancel"), sees=seen_by(context))
    if result.get("status") == "refused":
        return _refused_target(rid, result)
    if result.get("status") in _CANCEL_ACCEPTED:
        return ok(rid, result)
    return err(rid, ERR_CONFLICT, "What is running could not be stopped.",
               {"reason": result.get("code") or "cancel_failed", "detail": result.get("detail") or ""})


@method("runtime.work.background.promote", tier=TIER_CONSOLE)
def _runtime_work_background_promote(rid, params, context=None):
    """Send a running foreground tool call to the background now (``running_work.promote_to_background``).

    Params: ``work_id`` — the chat turn's (``chat_turn:<turn_id>``, then ``tool_call_id`` names its
    ``current_tool``) or a foreground ``tool_call`` child's (``tool_call:<turn_id>:<call_id>``).
    The call returns ``running_in_background`` to its turn within one poll; Cancel on the promoted
    row is ``runtime.work.cancel``. Refusals: ``invalid_request``, ``not_promotable``.
    """

    # Beside Stop, and for its reason: it asks the chat process too.
    return defer_answer(rid, "runtime.work.background.promote", context, lambda: _promote(rid, params or {}, context))


def _promote(rid, params, context):
    from agent_runtime.running_work import promote_to_background

    work_id = str(params.get("work_id") or "")
    if work_id and (hidden := _hidden(rid, context, work_id)) is not None:
        return hidden
    answer = promote_to_background(work_id, str(params.get("tool_call_id") or ""))
    if answer.get("status") == "invalid_request":
        return err(rid, ERR_INVALID_PARAMS, "work_id (a chat turn with tool_call_id, or a foreground tool call) is required.",
                   {"reason": "invalid_request"})
    if answer.get("status") == "ok":
        return ok(rid, {**answer, "work_id": params.get("work_id")})
    return err(rid, ERR_CONFLICT, "That tool call cannot be sent to the background.",
               {"reason": answer.get("code") or "not_promotable", "detail": answer.get("detail") or ""})


# ── what is running now: the list and the peek (RT-EVERY-ACTION-ETERNIA-SENDS-HAS-A-TYPED-CALL-ON-THE-
# RUNNING-HERMES). ``runtime.work.list`` is the BOARD's (``agent_runtime/rpc_methods/work_tasks.py``); these two are
# ``running.``-named so the two id spaces never share a method.

_RUNNING_LIST_PARAMS = frozenset({"kind", "limit", "sort"})


@method("runtime.work.running.list", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_work_running_list(rid, params, context=None):
    """What is running now (argv twin ``harness work list``): params ``kind``, ``limit`` (a positive int),
    ``sort`` (all optional) -> the argv verb's JSON envelope, verbatim — ``{schema_version, kind: "list",
    item_kind: "running_work", count, items, cursor, truncated, sources, counts, completeness}`` plus
    ``ambient`` when published (``running_work.surface.running_work_listing``, one builder). Refusal:
    ``invalid_request`` (+ ``supported`` for an unknown kind). Read off the running Hermes, so its own
    in-process lanes are counted from where they run."""
    from agent_runtime.running_work import running_work_listing

    if not isinstance(params, dict) or not set(params) <= _RUNNING_LIST_PARAMS:
        return err(rid, ERR_INVALID_PARAMS, "Only kind, limit and sort are accepted.", {"reason": "invalid_request"})
    kind, limit, sort = params.get("kind"), params.get("limit"), params.get("sort")
    if (kind is not None and not isinstance(kind, str)) or (sort is not None and not isinstance(sort, str)) or (
            limit is not None and (type(limit) is not int or limit < 1)):
        return err(rid, ERR_INVALID_PARAMS, "kind and sort are text; limit is a positive whole number.",
                   {"reason": "invalid_request"})
    # A list, but off the reader thread like Stop: it asks the chat process.
    return defer_read(rid, "runtime.work.running.list", context, lambda: ok(
        rid, running_work_listing(kind=kind or "", limit=limit, sort=sort, sees=seen_by(context))))
