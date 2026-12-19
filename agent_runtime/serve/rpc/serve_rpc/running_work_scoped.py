"""``runtime.work.running.scoped``: what is running now in one chat, agent or workspace, with one call.

Eternia follows running work with this call instead of reading the snapshot frame's
``running_work`` section (row ``RT-PKG-ETERNIA-FOLLOWS-RUNNING-AGENT-TURNS-WITH-ONE-CALL-OR-EVENT``):
the turn record plan's running-work capability and the boards' live runs (``kind: chat_turn``).

Params, all optional: at most one scope of ``session_id`` / ``persona_instance_id`` /
``workspace_id`` (non-empty text; with none, the 5 most recently started rows; a chat's scope
also answers the rows under its own by ``parent_work_id``, the agents it started), ``kind`` (one
running-now kind) and ``since_revision`` (the ``revision`` of the caller's last answer). Answer:
``{scope, rows: [lean row], sources: {lane: {status, reason?}}, generated_at, revision}``, or
``{scope, unchanged: true, generated_at, revision}`` when nothing but elapsed time moved since
``since_revision``. A lean row: ``work_id, kind, label, title, status, outcome, started_at,
finished_at, elapsed_seconds, parent_work_id, cancellable, background, owner {persona_id,
persona_instance_id, session_id}, workspace_id``, ``current_tool {name, call_id, preview, promotable,
elapsed_seconds, timeout_seconds}`` when a tool runs, a ``chat_turn``'s ``steerable``, and a
``tool_call``'s ``tool_call_id, command, tool_name, timeout_seconds, seconds_since_output,
tail_preview`` (each as the projection wrote it; absent stays absent). The scope rules and why a
poll is enough:
``agent_runtime/running_work/running/scoped.py``. The detail of one row is ``runtime.work.running.peek``.

Refused ``invalid_params`` with ``data.field``: an unknown key, a non-text or blank value, a second
scope; an unknown ``kind`` also carries ``supported``. Tier ``console``, as the list and the peek.
Read-only, on the read lane. Imports nothing under ``agent_runtime.snapshot``.
"""

from __future__ import annotations

from typing import Any

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.serve.rpc.serve_rpc.param_readers import read_text
from agent_runtime.serve.rpc.serve_rpc.protocol import ERR_HANDLER_FAILED, ERR_INVALID_PARAMS, RpcContext, defer_read, err, ok
from agent_runtime.serve.rpc.serve_rpc.registry import method

__layer__ = "lanes"
__all__ = ["RUNNING_WORK_SCOPED_METHOD", "SETTLED_DISPATCHES_METHOD", "running_work_scoped", "settled_dispatches"]

RUNNING_WORK_SCOPED_METHOD = "runtime.work.running.scoped"
_OTHER_KEYS = ("kind", "since_revision")
SETTLED_DISPATCHES_METHOD = "runtime.work.dispatches.settled"


def _refuse(key: str, sentence: str) -> ValueError:
    return ValueError(key)


def _invalid(rid: Any, field: str, **data: Any) -> dict:
    return err(rid, ERR_INVALID_PARAMS, "Invalid operation parameters.",
               {"reason": "invalid_parameters", "field": field, **data})


@method(RUNNING_WORK_SCOPED_METHOD, tier=TIER_CONSOLE, takes_client_scope=False)
def running_work_scoped(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The scope's running work, lean, or ``unchanged``."""

    from agent_runtime.running_work import SCOPE_KEYS

    params = params if isinstance(params, dict) else {}
    unknown = sorted(set(params) - set(SCOPE_KEYS) - set(_OTHER_KEYS))
    if unknown:
        return _invalid(rid, unknown[0])
    try:
        values = {key: read_text(params, key, refuse=_refuse, empty_ok=False, limit=400)
                  for key in (*SCOPE_KEYS, *_OTHER_KEYS)}
    except ValueError as exc:
        return _invalid(rid, str(exc))
    named = [key for key in SCOPE_KEYS if values[key] is not None]
    if len(named) > 1:
        # MUTATION: drop this refusal and test_a_malformed_call_is_refused's two-scope cases redden.
        return _invalid(rid, named[1])
    scope = (named[0], values[named[0]]) if named else None

    def answer() -> dict:
        from agent_runtime.running_work import running_work_in_scope
        from agent_runtime.running_work import UnknownWorkKind

        try:
            return ok(rid, running_work_in_scope(scope=scope, kind=values["kind"] or "",
                                                 since_revision=values["since_revision"] or ""))
        except UnknownWorkKind as exc:
            return _invalid(rid, "kind", supported=exc.supported)
        except Exception as exc:  # class name only, never the message
            return err(rid, ERR_HANDLER_FAILED, f"{RUNNING_WORK_SCOPED_METHOD} failed",
                       {"reason": "handler_failed", "method": RUNNING_WORK_SCOPED_METHOD,
                        "error_class": type(exc).__name__})

    return defer_read(rid, RUNNING_WORK_SCOPED_METHOD, context, answer)


@method(SETTLED_DISPATCHES_METHOD, tier=TIER_CONSOLE, takes_client_scope=False)
def settled_dispatches(rid: Any, params: dict, context: RpcContext | None = None) -> dict:
    """The settled agent requests since a revision: ``{rows: [{dispatch_id, persona_instance_id, session_id,
    state, notify_operator, completed_at}], revision}`` (``running_work.settled_dispatches``). Params, both
    optional: ``persona_instance_id`` (the sender; without it, the 5 newest of every agent's) and
    ``since_revision`` (the last answer's ``revision``). Refused ``invalid_params`` with ``data.field``."""

    from agent_runtime.running_work import parse_settled_revision, read_settled_dispatches

    params = params if isinstance(params, dict) else {}
    unknown = sorted(set(params) - {"persona_instance_id", "since_revision"})
    if unknown:
        return _invalid(rid, unknown[0])
    instance_id = params.get("persona_instance_id")
    if instance_id is not None and (not isinstance(instance_id, str) or not instance_id.strip() or len(instance_id) > 200):
        return _invalid(rid, "persona_instance_id")
    since = None
    if "since_revision" in params:
        since = parse_settled_revision(params["since_revision"]) if isinstance(params["since_revision"], str) else None
        if since is None:
            return _invalid(rid, "since_revision")

    def answer() -> dict:
        try:
            result = read_settled_dispatches(persona_instance_id=instance_id, since=since)
        except Exception as exc:  # class name only, never the message (a store path rides it)
            return err(rid, ERR_HANDLER_FAILED, f"{SETTLED_DISPATCHES_METHOD} failed",
                       {"reason": "handler_failed", "error_class": type(exc).__name__})
        return ok(rid, result)

    return defer_read(rid, SETTLED_DISPATCHES_METHOD, context, answer)
