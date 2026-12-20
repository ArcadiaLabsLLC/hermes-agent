"""Work agents hand each other: dispatched tasks, where they go, and their delivery back to the sender.

- ``agent_chat/``: the agent-chat tool's handlers (``tools/agent_chat_tool.py`` registers them).
- ``agent_chat_dispatch/``: every ``agent_chat_send``: the request queued on the target's chat root, its reply to
  the sender, or the one peer call to a paired machine.
- ``agent_request_route.py``: where an agent request goes, one route from the target an agent names.
- ``delivery_directive.py``: the orphan-worktree janitor: captures the diff of harness worktrees no open run owns,
  then removes them.
- ``delivery_turn.py``: the reply turn a settled request queues on its sender's root, and the block it carries.
- ``dispatch_session_policy.py``: which chat session a dispatched agent-to-agent task lands in, one authority.
- ``relay_policy.py``: the relay policy for agent-to-agent chat orchestration.
- ``target_policy.py``: the target-ambiguity policy for agent-chat and mission-chat targeting.

Outside code imports ``agent_runtime.running_work``, never this folder.
"""

__layer__ = "models"
