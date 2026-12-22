"""The gateway turn's Launcher link, and a Mission Control chat's agent built by its own lane."""
from __future__ import annotations

from agent_runtime.app_functions import launcher_app_functions as app

__layer__ = "lanes"


def bind_app_function_turn(sid, session):
    from agent_runtime.chat_turn import is_operator, pin_session

    if not is_operator(session):
        return app.bind_launcher_link(None)
    # A Mission Control chat's turn carries the Launcher link of the request that sent it (the
    # operator lane binds it around the submit, and the turn thread inherits it): the session never
    # gets a link record of its own, which would answer the chat's Launcher tools on a sink nobody reads.
    pin_session(session)
    return app.bind_launcher_link(app.current_launcher_link())


def reset_app_function_turn(token):
    app.reset_launcher_link(token)


def operator_agent(sid, source):
    """A Mission Control chat's agent, built by its own lane (``agent_runtime.chat_turn.engine.operator_gateway_turn``),
    or None: ``tui_gateway.agent_factory._make_agent`` asks before it resolves a model of its own."""
    from agent_runtime.chat_turn import construct, is_operator

    if not is_operator({"source": source}):
        return None
    return construct(sid)
