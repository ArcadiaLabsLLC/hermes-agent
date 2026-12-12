"""Making and managing workspaces: one folder for the verbs that create, move, scope and list them.

- ``workspace_create``: workspace creation, one implementation reached by the CLI verb and the RPC method.
- ``workspace_manage``: managing a workspace that already exists (unarchive, move realm), one implementation per verb.
- ``workspace_scope``: which persona instances a lane working inside a workspace is advertised to and resolves.
- ``workspace_categories``: a workspace's content: its five categories, its guidance and the share rule.
- ``workspace_template``: copying a source workspace's authored structure into a freshly created one.
- ``scope_activation``: parking the workspace and realm scope pointers, one implementation reached two ways.
- ``workspace_rows``: the workspace and realm wire rows the snapshot frame, entity rows and reads project.
- ``workspace_lists``: the workspace and realm lists as Eternia reads them, with the active and default ids.

Outside code imports ``agent_runtime.workspaces``, never this folder.
"""

__layer__ = "models"
