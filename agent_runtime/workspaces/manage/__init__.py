"""A workspace's content (creating, listing and managing workspaces is workspace-admin's).

- ``default_scope``: The default workspace scope (``ensure_default_scope``): the fixed-id realm and workspace, made where missing, and the pointer park
- ``workspace_categories``: a workspace's content: its five categories, its guidance and the share rule.

Outside code imports ``agent_runtime.workspaces``, never this folder.
"""

__layer__ = "models"
