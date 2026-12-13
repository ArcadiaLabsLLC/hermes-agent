"""The socket and its stream: one durable socket per runtime root, its subscriptions, request control and its pushes.

- ``serve_socket/``: the socket lane, one durable multi-client serve per runtime root.
- ``serve_office_subscriptions``: office push, a re-envelope of an existing derivation, never a second one.
- ``serve_peer_directory_subscriptions``: the serve's push lane for the paired-install directory.
- ``serve_workspace_subscriptions``: per-workspace push to this serve's own connected clients.
- ``request_control``: cooperative control for long-lived Harness requests.
- ``list_changes``: ``runtime.lists.changed``, which list a subscribed Eternia should read again, and nothing else.
- ``instance_push``: ``runtime.persona.instance.changed``, the push that says an agent's working state moved.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
