"""Authenticated Console suggestion settings and exact-conversation methods."""
from functools import partial

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.console import CHAT_PREFIX, SETTINGS_PREFIX, SUGGESTION_OPERATIONS
from agent_runtime.serve import err, ok, defer_or_inline
from agent_runtime.serve import method

__layer__ = "lanes"


def _suggestion_answer(operation, rid, params, context):
    if context is None or context.console_suggestions is None:
        return err(rid, 4090, "Suggestions unavailable", {"reason": "service_unavailable"})
    return ok(rid, context.console_suggestions().call(operation, context, params))


def _dispatch(operation, rid, params, context=None):
    prefix, verb = operation.split(".")
    name = (SETTINGS_PREFIX if prefix == "settings" else CHAT_PREFIX) + "." + verb
    return defer_or_inline(rid, name, context, partial(_suggestion_answer, operation, rid, params, context))


for _operation in SUGGESTION_OPERATIONS:
    _prefix, _verb = _operation.split(".")
    method((SETTINGS_PREFIX if _prefix == "settings" else CHAT_PREFIX) + "." + _verb, tier=TIER_CONSOLE)(
        partial(_dispatch, _operation))
