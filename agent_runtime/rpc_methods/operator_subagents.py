"""Console-private owned child inspection and commands on the existing lane."""
import logging
from functools import partial

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.vocabulary import Refusal as WireRefusal
from agent_runtime.subagents import OPERATIONS, WRITES, Refusal
from agent_runtime.serve_methods import defer_or_inline, err, ok
from agent_runtime.serve_methods import method

__layer__ = "lanes"

logger = logging.getLogger(__name__)


def _subagent_reply(operation, rid, params):
    from agent_runtime.chat_verbs import inspect_operator

    try:
        return ok(rid, inspect_operator(operation, params))
    except WireRefusal:
        raise
    except Exception:
        reason = Refusal.UNKNOWN if operation in WRITES else Refusal.UNAVAILABLE
        # The wire reply is a fixed refusal, so this line is the only trace of what actually failed.
        logger.exception("subagents.%s failed unclassified; replying reason=%s", operation, reason)
        return err(rid, 4090, "Subagent outcome could not be verified.", {"reason": reason})


def _dispatch(operation, rid, params, context=None):
    name = "runtime.operator.conversation.subagents." + operation
    return defer_or_inline(rid, name, context, lambda: _subagent_reply(operation, rid, params))


for _operation in OPERATIONS:
    method("runtime.operator.conversation.subagents." + _operation, tier=TIER_CONSOLE)(
        partial(_dispatch, _operation))
