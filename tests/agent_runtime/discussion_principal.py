"""Test console: this computer's own (the dispatcher marks it the operator). Request tests exercise the real serve
dispatcher separately."""
from agent_runtime.chats import ChatPrincipal
from agent_runtime.discussions import execute_discussion


def call(service, operation, params, **kwargs):
    return execute_discussion(service, operation, params, principal=ChatPrincipal(
        client_scope=params.get("client_scope") if isinstance(params, dict) else None, operator=True), **kwargs)
