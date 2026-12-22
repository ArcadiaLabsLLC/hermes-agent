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
from agent_runtime.serve import ERR_CONFLICT, ERR_INVALID_PARAMS, ERR_NOT_FOUND, err, ok
from agent_runtime.serve import method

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
    """What a paired account may see of the running work: the rows of the chats its chat list would show it. None for
    this computer's own console, which sees every row."""
    from agent_runtime.chats import account_reads_chat

    principal = context.principal if context is not None else None
    if principal is None:
        return None
    # One answer per chat and per call.
    reads = functools.cache(lambda session: account_reads_chat(session, principal.client_scope))
    return lambda row: reads((row.get("owner") or {}).get("session_id") or "")


def _hidden(rid, context, work_id):
    """The refusal of a row the caller's account may not see, as of one that is not there; None when it may."""
    from agent_runtime.running_work import ended_on_the_owner, find_work_row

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
    from agent_runtime.running_work import stop_running

    params = params or {}
    work_id, refusal = _work_id(rid, params)
    if refusal is not None:
        return refusal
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

    from agent_runtime.running_work import promote_to_background

    params = params or {}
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
    # MUTATION: drop ``limit=limit`` and test_the_list_cuts_at_its_limit reddens.
    return ok(rid, running_work_listing(kind=kind or "", limit=limit, sort=sort, sees=seen_by(context)))


@method("runtime.work.running.peek", tier=TIER_CONSOLE, takes_client_scope=False)
def runtime_work_running_peek(rid, params, context=None):
    """A bounded read-only look at one running thing (argv twin ``harness work peek``): exactly
    ``work_id`` -> ``running_work.peek_work``'s payload (``work_id``, ``work_kind``, ``found: true``,
    ``row``, ``tail_available``, ``tail``, ``tail_limit``, ``consumed: false``, ``tail_reason``).
    Consumes nothing. Refusals: ``invalid_request`` (no id, or a malformed one), ``not_found``. On the
    running Hermes the in-process output buffers are its own, so a tail the cold child could not read is
    available here."""
    from agent_runtime.running_work import peek_work

    work_id = params.get("work_id") if isinstance(params, dict) else None
    if set(params or {}) != {"work_id"} or not isinstance(work_id, str) or not work_id.strip():
        return err(rid, ERR_INVALID_PARAMS, "work_id is required.", {"reason": "invalid_request"})
    if (hidden := _hidden(rid, context, work_id.strip())) is not None:
        return hidden
    payload = peek_work(work_id.strip())
    if payload.get("found"):
        return ok(rid, payload)
    if payload.get("error") == "malformed_work_id":
        return err(rid, ERR_INVALID_PARAMS, "That is not a running-now id.",
                   {"reason": "invalid_request", "work_id": payload.get("work_id")})
    return err(rid, ERR_NOT_FOUND, "Nothing running now has that id (a task id is not a running-now id).",
               {"reason": "not_found", "work_id": payload.get("work_id")})
