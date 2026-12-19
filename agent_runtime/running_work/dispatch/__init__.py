"""Work agents hand each other: dispatched tasks, where they go, and their delivery back to the sender.

- ``agent_chat/``: the agent-chat tool's handlers (``tools/agent_chat_tool.py`` registers them).
- ``agent_chat_dispatch/``: execution for every ``agent_chat_send``, the target's turn run natively in this Hermes.
- ``agent_chat_remote.py``: one JSON-RPC call to a paired install, dialled and closed (the whole client half).
- ``agent_request_route.py``: where an agent request goes, one route from the target an agent names.
- ``delivery_capability.py``: explicit async-delivery declarations over upstream's session contextvar.
- ``delivery_directive.py``: the orphan-worktree janitor: captures the diff of harness worktrees no open run owns,
  then removes them.
- ``delivery_feed.py``: the push feed that tells watching connections an operator channel's deliveries changed.
- ``dispatch_delivery/``: the serve-hosted delivery drain, the half that makes ``wait: false`` honest.
- ``dispatch_session_policy.py``: which chat session a dispatched agent-to-agent task lands in, one authority.
- ``dispatch_store/``: the durable store for detached agent-to-agent dispatches (``wait: false``).
- ``relay_policy.py``: the relay policy for agent-to-agent chat orchestration.
- ``target_policy.py``: the target-ambiguity policy for agent-chat and mission-chat targeting.
- ``peer_dialler.py``: the one dialler slot every call to another install dials through, filled by the process
  entry.

Outside code imports ``agent_runtime.running_work``, never this folder.
"""

__layer__ = "models"
