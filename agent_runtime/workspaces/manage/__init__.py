"""A workspace's content and the roster it scopes (creating, listing and managing workspaces is workspace-admin's).

- ``default_scope``: The default workspace scope (``ensure_default_scope``): the fixed-id realm and workspace, made where missing, and the pointer park
- ``workspace_scope``: which persona instances a lane working inside a workspace is advertised to and resolves.
- ``workspace_categories``: a workspace's content: its five categories, its guidance and the share rule.

Outside code imports ``agent_runtime.workspaces``, never this folder.
"""

__layer__ = "models"
