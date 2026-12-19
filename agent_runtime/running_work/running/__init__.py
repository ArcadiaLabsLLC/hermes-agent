"""What is running now: running work of every kind, its builds, and cancelling or restarting it.

- ``approval_presence.py``: a pending approval rides the ``running_work`` section, raised and settled as stream events.
- ``build_rows.py``: the ``build`` row, one shape for all three sources.
- ``chat_turn_facts.py``: what a chat-turn row reads beside the journal, one fail-safe helper each.
- ``ended.py``: agent work that ended a moment ago (the retention window, the outcome words, the kept-row marker).
- ``lanes_build.py``: the ``build`` lane (agent-started, announced and detected builds as one row kind).
- ``lanes_delegation.py``: the background-delegation lane: subagent delegations read from a chat session's
  durable store, with their status and progress.
- ``lanes_chat_turn.py``: the in-flight mission-chat turn lane, with its foreground tool-call children and whether
  each turn can be stopped here.
- ``lanes_dispatch.py``: the detached-dispatch lane: agent-to-agent dispatches still running, read from the
  dispatch store.
- ``lanes_cron_ledger.py``: the cron lane's durable answer, for a process that is not the scheduler.
- ``lanes_messaging.py``: the ``messaging_turn`` lane, a platform message from queueing until its turn settles.
- ``lanes_process.py``: the lanes whose liveness is a process this runtime owns.
- ``lanes_schedule.py``: the ``scheduled_turn`` lane, a scheduler fire from queueing until its turn settles.
- ``ownership.py``: who owns what (the head home, the store paths, PID identity, the session owner).
- ``process_presence.py``: a terminal background process publishes its own start and end on the stream lane.
- ``projection.py``: the unified ``running_work`` projection, what is running right now (never board tasks).
- ``row_context.py``: who asked for a piece of running work, the workspace it runs in, and its plan's steps.
- ``rows.py``: the row and source shape every lane emits.
- ``scoped.py``: what is running now in one scope (a chat's, an agent's or a workspace's).
- ``settled_dispatches.py``: an account's settled agent requests (dispatches) since a revision.
- ``surface.py``: the public surface (the collector table, ``build_running_work``, row lookup, peek and cancel).
- ``vocabulary.py``: the running_work vocabulary.
- ``builds/``: builds as a first-class ``running_work`` kind.

Outside code imports ``agent_runtime.running_work``, never this folder.
"""

__layer__ = "models"
