"""Console history controls: the same exact-conversation RPC boundary.

Each call is one of ``chat_undo``'s functions, loaded when it is first asked.
"""
from functools import partial

from agent_runtime import chat_undo
from agent_runtime.rpc_methods.first_call import first_call
from agent_runtime.rpc_methods.operator_inspection import _inspect_off_reader
from agent_runtime.serve_methods import defer_or_inline, err, method, ok
from agent_runtime.vocabulary import TIER_CONSOLE

__layer__ = "lanes"


def _with_a_guest(home, chat):
    """Asked of the bot's own record: this runs in the serve, and only the chat owner is handed ``chat_binding``'s answer."""
    from agent_runtime.install_roots import runs_here

    if not runs_here("agent_runtime.messaging.platforms"):  # no phone connects a bot
        return False
    from agent_runtime.messaging import with_a_guest

    return with_a_guest(home, chat)


def _mutate_off_reader(rid, params, context, operation, mutate):
    def reply():
        try:
            return ok(rid, mutate(params))
        except Exception as exc:
            from agent.checkpoints.pruning import CheckpointStoreBusy

            if not isinstance(exc, CheckpointStoreBusy):
                raise
            return err(rid, 4090, "File history is busy. Try again shortly.", {"reason": "checkpoint_store_busy"})
    return defer_or_inline(rid, operation, context, reply)


_undo = partial(first_call, chat_undo)
_reads_first = partial(_inspect_off_reader, read_lane=True)  # a person waits on it: the read lane

#: (the call, what it runs, the lane and the refusals it answers with)
_CALLS = (
    ("runtime.operator.conversation.history.preview",
     partial(_undo("preview_operator_history"), with_a_guest=_with_a_guest), _inspect_off_reader),
    ("runtime.operator.conversation.history.apply",
     partial(_undo("apply_operator_history"), with_a_guest=_with_a_guest), _mutate_off_reader),
    ("runtime.operator.conversation.history.status", _undo("operator_history_status"), _inspect_off_reader),
    ("runtime.operator.conversation.history.origin", _undo("operator_history_origin"), _reads_first),
    ("runtime.operator.conversation.history.pending", _undo("operator_history_pending"), _reads_first),
    ("runtime.operator.conversation.history.cancel_unapplied", _undo("cancel_unapplied_history"), _mutate_off_reader),
    ("runtime.operator.conversation.checkpoints", _undo("list_operator_checkpoints"), _inspect_off_reader),
    ("runtime.operator.conversation.checkpoint.preview", _undo("preview_operator_checkpoint"), _inspect_off_reader),
    ("runtime.operator.conversation.checkpoint.restore", _undo("restore_operator_checkpoint"), _mutate_off_reader),
    ("runtime.operator.conversation.checkpoint.status", _undo("operator_checkpoint_status"), _inspect_off_reader),
    ("runtime.operator.conversation.checkpoint.recover", _undo("recover_operator_checkpoint"), _mutate_off_reader),
    ("runtime.operator.conversation.turn.changes", _undo("operator_turn_changes"), _inspect_off_reader),
    ("runtime.operator.conversation.undo.preview", _undo("preview_operator_undo"), _inspect_off_reader),
    ("runtime.operator.conversation.undo.apply", _undo("apply_operator_undo"), _mutate_off_reader),
    ("runtime.operator.conversation.undo.status", _undo("operator_undo_status"), _inspect_off_reader),
    ("runtime.operator.conversation.undo.recover", _undo("recover_operator_undo"), _mutate_off_reader),
    ("runtime.operator.conversation.redo.available", _undo("operator_redo_available"), _inspect_off_reader),
    ("runtime.operator.conversation.redo.preview", _undo("preview_operator_redo"), _inspect_off_reader),
    ("runtime.operator.conversation.redo.apply", _undo("apply_operator_redo"), _mutate_off_reader),
)


def _register(name, run, lane):
    @method(name, tier=TIER_CONSOLE)
    def call(rid, params, context=None):
        return lane(rid, params, context, name, run)


for _call in _CALLS:
    _register(*_call)
