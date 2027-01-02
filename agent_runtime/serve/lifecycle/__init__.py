"""Local serve recovery: reconciles one local runtime root and reports the authenticated boot or replaces it on request.

- ``serve_lifecycle/``: local serve lifetime; recovery coordinates discovery and operator restart.
- ``serve_busy``: the ``busy`` frame, when the liveness pump announces it, and the quiet-request ``request_progress`` frame.
- ``serve_idle``: what holds an idle drain or a drain for restart (``IdleDrainHold``).
- ``gateway_attach``: ensures this root's sessions-only session owner and mints a host ticket to dial it
  (``runtime.gateway.attach``).
- ``engine_report``: which engine folders this program really imports from
  (``runtime.engines.in_use``).
- ``loaded_report``: which packages this program holds, by name and size (``runtime.loaded_code``), and what it works on
  while Eternia records (``runtime.jobs.record``).
- ``owner_change``: the other Hermes programs that may hold this root, which of them leaves for Eternia and how the
  person stops one, and the clean stop before an install's files are replaced.
- ``account_left``: asked before each turn and tool call: may this process still work in its account's folder.
- ``eternia_open``: whether Eternia is open, for whoever acts only while it is.
- ``owner_away``: no session owner in a data root that is emptied, removed or moved, and none may start there.
- ``owner_start``: takes out of that owner's start what it does twice or for nothing.
- ``owner_loops``: holds back that owner's loops for what Eternia has not, until something of theirs is there.
- ``owner_pipe``: on Windows, that owner's control pipe waits until somebody comes, and its stop comes as somebody too.
- ``owner_sleep``: that owner's housekeeping and the terminal's tidying sleep until they are told or due.
- ``owner_listener``: so does its listener, where one may run: a phone listens on no port.
- ``owner_rest``: an owner that was asked to leave leaves also when its chats are never all quiet at once.
- ``files_replaced``: Hermes' files were replaced while it runs: the next turns wait for the restart.
- ``stop_words``: what a person reads when Hermes stopped in the middle of an answer.
- ``last_answers``: Eternia was closed, or this Hermes stopped, while agents answer: they end first, and what waits for the person stays open.
- ``owner_whole``: puts Eternia's part on the gateway once that is whole, and has an owner without it leave.
- ``turn_steps``: names what a turn computes as it begins and ends in a recording, and has its settings asked once.
- ``owner_token_memo``: that owner remembers the count of a message's tokens by what it says, and keeps no text for it.
- ``owner_model_list``: the public list of all models is read in parts that stop nobody, and its equal parts are held once.
- ``owner_held_once``: Hermes' own words are held once for all its homes, and each open log file holds a small buffer.
- ``owner_folders``: a turn works out once which profile a home is.
- ``turns_stand_back``: an agent's turn lets go of the processor for a moment while a person waits for an answer.
- ``chats_first``: that owner's line to its chats is made before the engine and the tool servers take their turns.
- ``owner_tool_servers``: has a chat owner take chats before it has reached its agents' tool servers, and end that
  search before it closes them.
- ``gateway_listener/``: keeps the desktop serve's LAN gateway listener bound to the saved listen and access
  settings and publishes each change to discovery and paired peers.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
