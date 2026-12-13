"""Local serve recovery: reconciles one local runtime root and reports the authenticated boot or replaces it on request.

- ``serve_lifecycle/``: local serve lifetime; recovery coordinates discovery and operator restart.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
