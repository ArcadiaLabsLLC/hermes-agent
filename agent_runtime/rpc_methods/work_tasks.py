"""Console-private Task methods (``runtime.work.<operation>``); every board read and git write runs off the reader lane.

A Task is a row of a workspace board. What is running now (processes, builds, sub-agents, agent requests, tool
calls) is ``agent_runtime/rpc_methods/work.py``'s ``runtime.work.{cancel,restart,background.promote}`` —
a separate id space; the messages here say "task" so a refusal is never read as one about running
things (RT-WORK-WORD-MEANS-TASKS-AND-RUNNING-THINGS).
"""
from agent_runtime.vocabulary import TIER_CONSOLE
from agent_runtime.rpc_methods.account_fence import workspace_reader
from agent_runtime.rpc_methods.chat_goal import note_who_asked
from agent_runtime.rpc_methods.work import seen_by
from agent_runtime.work import WORK_METHODS, Reason, WorkRefused
from agent_runtime.serve_methods import defer_or_refuse, err, ok

__layer__ = "lanes"


def _work_reply(rid, operation, params, authority, executor=None, sees=None, reads=None, context=None):
    from agent_runtime.work import conversation_targets, work_request

    try:
        if operation == "targets":
            return ok(rid, conversation_targets(params, authority, reads=reads))
        answer = work_request(operation, params, authority, executor=executor, sees=sees, reads=reads)
        if answer.get("goal_mode") == "until_done":
            _note_whose_goal(context, answer["task"])
        return ok(rid, answer)
    except WorkRefused:
        raise
    except (KeyError, TypeError, ValueError):
        return err(rid, -32602, "Invalid task request.", {"reason": Reason.INVALID})


def _note_whose_goal(context, task):
    """The claimed task's run goes on by the goal it set on the agent's chat."""
    from agent_runtime.agents import PersonaInstanceStore

    agent = PersonaInstanceStore().get(task["taken"]["persona_instance_id"])
    note_who_asked(context, agent.default_chat_session_id)


def _work_method(operation, name):
    def handle(rid, params, context):
        return defer_or_refuse(rid, name, context,
                               lambda: _work_reply(rid, operation, params, context.authority,
                                                   executor=context.work_executor() if context.work_executor else None,
                                                   sees=seen_by(context), reads=workspace_reader(context),
                                                   context=context))
    return handle


OPERATIONS = WORK_METHODS


def register(method):
    for operation in OPERATIONS:
        name = "runtime.work." + operation
        method(name, tier=TIER_CONSOLE)(_work_method(operation, name))
    name = "runtime.operator.conversation.targets"
    method(name, tier=TIER_CONSOLE)(_work_method("targets", name))
