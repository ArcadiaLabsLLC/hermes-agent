"""Eternia's app functions offered to agents as tools, their answers, and who is calling.

- ``launcher_app_functions``: Eternia's app functions as agent tools (the catalog listed over the serve connection, one
  tool per entry, each call a request on that connection).
- ``launcher_app_function_answers``: what an app-function answer means to the model (a typed refusal or a result).
- ``authority_answerers``: on a session-authority turn, the one connection per chat that declared it answers app
  functions, and the turn's link to it.
- ``launcher_invocation``: runtime-owned placement identity (channel, session, turn) stamped on app-function requests.

Outside code imports ``agent_runtime.chat_tools``, never this folder.
"""

__layer__ = "models"
