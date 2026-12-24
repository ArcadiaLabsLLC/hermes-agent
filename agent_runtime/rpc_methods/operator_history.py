"""Console history controls: the same exact-conversation RPC boundary."""
from functools import partial

from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.chat_undo import (
    apply_operator_history,
    preview_operator_history,
    operator_history_status,
    operator_history_origin,
)
from agent_runtime.chat_undo import (
    list_operator_checkpoints,
    preview_operator_checkpoint,
    restore_operator_checkpoint,
    operator_checkpoint_status,
    recover_operator_checkpoint,
)
from agent_runtime.chat_undo import operator_turn_changes, preview_operator_undo
from agent_runtime.chat_undo import (
    apply_operator_undo,
    apply_operator_redo,
    operator_undo_status,
    recover_operator_undo,
)
from agent_runtime.chat_undo import preview_operator_redo, operator_redo_available
from agent_runtime.chat_undo import operator_history_pending, cancel_unapplied_history
from agent_runtime.rpc_methods.operator_inspection import _inspect_off_reader
from agent_runtime.serve_methods import method
from agent_runtime.serve_methods import defer_or_inline, ok, err
from agent.checkpoints.pruning import CheckpointStoreBusy

__layer__ = "lanes"


def _with_a_guest(home, chat):
    """Asked of the bot's own record: this runs in the serve, and only the chat owner is handed ``chat_binding``'s answer."""
    from agent_runtime.install_roots import runs_here

    if not runs_here("agent_runtime.messaging.platforms"):  # no phone connects a bot
        return False
    from agent_runtime.messaging import with_a_guest

    return with_a_guest(home, chat)


@method("runtime.operator.conversation.history.preview", tier=TIER_CONSOLE)
def preview_history(rid, params, context=None):
    return _inspect_off_reader(rid, params, context,
                              "runtime.operator.conversation.history.preview",
                              partial(preview_operator_history, with_a_guest=_with_a_guest))


@method("runtime.operator.conversation.history.apply", tier=TIER_CONSOLE)
def apply_history(rid, params, context=None):
    return _mutate_off_reader(rid, params, context,
                              "runtime.operator.conversation.history.apply",
                              partial(apply_operator_history, with_a_guest=_with_a_guest))


@method("runtime.operator.conversation.checkpoints", tier=TIER_CONSOLE)
def checkpoints(rid, params, context=None):
    return _inspect_off_reader(rid, params, context,
                              "runtime.operator.conversation.checkpoints", list_operator_checkpoints)


@method("runtime.operator.conversation.checkpoint.preview", tier=TIER_CONSOLE)
def preview_checkpoint(rid, params, context=None):
    return _inspect_off_reader(rid, params, context,
                              "runtime.operator.conversation.checkpoint.preview", preview_operator_checkpoint)


@method("runtime.operator.conversation.checkpoint.restore", tier=TIER_CONSOLE)
def restore_checkpoint(rid, params, context=None):
    return _mutate_off_reader(rid, params, context,
                              "runtime.operator.conversation.checkpoint.restore", restore_operator_checkpoint)


@method("runtime.operator.conversation.history.status", tier=TIER_CONSOLE)
def history_status(rid, params, context=None):
    return _inspect_off_reader(rid, params, context,
                              "runtime.operator.conversation.history.status", operator_history_status)


@method("runtime.operator.conversation.history.origin", tier=TIER_CONSOLE)
def history_origin(rid, params, context=None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.history.origin", operator_history_origin,
                              read_lane=True)


@method("runtime.operator.conversation.history.pending", tier=TIER_CONSOLE)
def history_pending(rid, params, context=None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.history.pending", operator_history_pending,
                              read_lane=True)


@method("runtime.operator.conversation.history.cancel_unapplied", tier=TIER_CONSOLE)
def history_cancel_unapplied(rid, params, context=None):
    return _mutate_off_reader(rid, params, context, "runtime.operator.conversation.history.cancel_unapplied", cancel_unapplied_history)


@method("runtime.operator.conversation.checkpoint.status", tier=TIER_CONSOLE)
def checkpoint_status(rid, params, context=None):
    return _inspect_off_reader(rid, params, context,
                              "runtime.operator.conversation.checkpoint.status", operator_checkpoint_status)


@method("runtime.operator.conversation.turn.changes", tier=TIER_CONSOLE)
def turn_changes(rid, params, context=None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.turn.changes", operator_turn_changes)


@method("runtime.operator.conversation.undo.preview", tier=TIER_CONSOLE)
def undo_preview(rid, params, context=None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.undo.preview", preview_operator_undo)


@method("runtime.operator.conversation.redo.available", tier=TIER_CONSOLE)
def redo_available(rid, params, context=None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.redo.available", operator_redo_available)


@method("runtime.operator.conversation.redo.preview", tier=TIER_CONSOLE)
def redo_preview(rid, params, context=None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.redo.preview", preview_operator_redo)


@method("runtime.operator.conversation.redo.apply", tier=TIER_CONSOLE)
def redo_apply(rid, params, context=None):
    return _mutate_off_reader(rid, params, context, "runtime.operator.conversation.redo.apply", apply_operator_redo)


@method("runtime.operator.conversation.undo.apply", tier=TIER_CONSOLE)
def undo_apply(rid, params, context=None):
    return _mutate_off_reader(rid, params, context, "runtime.operator.conversation.undo.apply", apply_operator_undo)


@method("runtime.operator.conversation.undo.status", tier=TIER_CONSOLE)
def undo_status(rid, params, context=None):
    return _inspect_off_reader(rid, params, context, "runtime.operator.conversation.undo.status", operator_undo_status)


@method("runtime.operator.conversation.undo.recover", tier=TIER_CONSOLE)
def undo_recover(rid, params, context=None):
    return _mutate_off_reader(rid, params, context, "runtime.operator.conversation.undo.recover", recover_operator_undo)


@method("runtime.operator.conversation.checkpoint.recover", tier=TIER_CONSOLE)
def checkpoint_recover(rid, params, context=None):
    return _mutate_off_reader(rid, params, context, "runtime.operator.conversation.checkpoint.recover", recover_operator_checkpoint)


def _mutate_off_reader(rid, params, context, operation, mutate):
    def reply():
        try:
            return ok(rid, mutate(params))
        except CheckpointStoreBusy:
            return err(rid, 4090, "File history is busy. Try again shortly.", {"reason": "checkpoint_store_busy"})
    return defer_or_inline(rid, operation, context, reply)
