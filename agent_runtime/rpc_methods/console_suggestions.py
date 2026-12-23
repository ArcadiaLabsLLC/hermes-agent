"""Authenticated calls on the suggestion setting."""
from functools import partial

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.console import SETTINGS_PREFIX, SUGGESTION_OPERATIONS
from agent_runtime.serve_methods import err, ok, defer_or_inline
from agent_runtime.serve_methods import method

__layer__ = "lanes"


def _suggestion_answer(operation, rid, params, context):
    if context is None or context.console_suggestions is None:
        return err(rid, 4090, "Suggestions unavailable", {"reason": "service_unavailable"})
    return ok(rid, context.console_suggestions().call(operation, context, params))


def _dispatch(operation, rid, params, context=None):
    return defer_or_inline(rid, f"{SETTINGS_PREFIX}.{operation}", context,
                           partial(_suggestion_answer, operation, rid, params, context))


for _operation in SUGGESTION_OPERATIONS:
    method(f"{SETTINGS_PREFIX}.{_operation}", tier=TIER_CONSOLE)(partial(_dispatch, _operation))
