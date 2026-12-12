"""The agent-chat tool's handlers — imported by ``tools/agent_chat_tool.py``, which
holds the seven ``registry.register`` calls and nothing else (upstream discovery
imports a ``tools/`` module only if its AST registers something, and a
subdirectory only if it has an ``__init__.py``; nothing here registers, so
discovery never imports these modules on their own).

Package map (lane B1, sheet ``god-file-layout-sheets/agent_chat_tool.md`` §1).
Layers point down (models <- policy <- stores <- lanes <- wiring); this map is
``lanes`` because it imports the handlers; W0-G6 checks the layers here (the
package sits under ``agent_runtime/``), while the registrar under ``tools/`` is
not walked.

    tools/agent_chat_tool.py   wiring   the ENTRY: the contract docstring + the six registrations
    agent_runtime/running_work/dispatch/agent_chat/
      __init__.py    lanes    this map; nothing registers here
      schemas.py     models   the six AGENT_CHAT_*_SCHEMA tables and the two limits (a TABLE module)
      lane.py        lanes    the helpers every handler shares: the refusal reply, the scope switch,
                              the persona token, chat-lane membership, the limit clamp
      send.py        lanes    agent_chat_send = Send phases + _REQUEST_REFUSALS; every request is dispatched
      detached.py    lanes    the dispatch every request takes, and agent_chat_dispatches
      threads.py     lanes    agent_chat_threads, agent_chat_open, agent_chat_log_path, the lane target resolver
      remote.py      lanes    the far-install reads and agent_chat_installs
      query.py       lanes    harness_query: the in-turn door onto agent_runtime.harness_query (HQ1)

    entry point                                   opens
    agent_chat_send                               send -> route -> detached -> lane
    agent_chat_dispatches                         detached -> lane
    agent_chat_threads                            threads -> remote (machine=, cached) -> lane
    agent_chat_open                               threads -> route -> remote (paired address) -> lane
    agent_chat_installs                           remote -> lane
    agent_chat_log_path                           threads -> lane
    harness_query                                 query -> agent_runtime.harness_query
    peer_directory's target / membership reads    threads, lane
"""

from __future__ import annotations

from agent_runtime.running_work.dispatch.agent_chat import detached, lane, query, remote, schemas, send, threads
from agent_runtime.running_work.dispatch.agent_chat.detached import (
    DISPATCH_FILTERS,
    FILTER_DONE,
    FILTER_RUNNING,
    agent_chat_dispatches,
)
from agent_runtime.running_work.dispatch.agent_chat.lane import (
    SCOPE_OFF,
    refusal_json,
    scope_off,
    session_belongs_to_chat_lane,
)
from agent_runtime.running_work.dispatch.agent_chat.remote import (
    agent_chat_installs,
)
from agent_runtime.running_work.dispatch.agent_chat.schemas import (
    AGENT_CHAT_DISPATCHES_SCHEMA,
    AGENT_CHAT_INSTALLS_SCHEMA,
    AGENT_CHAT_LOG_PATH_SCHEMA,
    AGENT_CHAT_OPEN_SCHEMA,
    AGENT_CHAT_SEND_SCHEMA,
    AGENT_CHAT_THREADS_SCHEMA,
)
from agent_runtime.running_work.dispatch.agent_chat.send import (
    Send,
    agent_chat_send,
)
from agent_runtime.running_work.dispatch.agent_chat.threads import (
    agent_chat_log_path,
    agent_chat_open,
    agent_chat_threads,
    resolve_chat_lane_target,
)

__layer__ = "lanes"
