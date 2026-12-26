"""The socket and its stream: one durable socket per runtime root, its subscriptions, request control and its pushes.

- ``serve_socket/``: the socket lane, one durable multi-client serve per runtime root.
- ``serve_peer_directory_subscriptions``: the serve's push lane for the paired-install directory.
- ``serve_workspace_subscriptions``: per-workspace push to this serve's own connected clients.
- ``asked_pushes``: one lane per paired account, where each push about a workspace asks the account rule as it is sent.
- ``list_changes``: ``runtime.lists.changed``, which list a subscribed Eternia should read again, and nothing else.
- ``owner_activity``: what the session owner logged about its chats, told to the lists, the working light and the
  approvals watchers.
- ``instance_push``: ``runtime.persona.instance.changed``, the push that says an agent's working state moved.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
