"""Named calls: the registry of named calls and one handler file per area, and the serve's wiring on upstream's gateway server.

- ``serve_rpc/``: the METHOD lane, named JSON-RPC 2.0 methods on the serve transports.
- ``gateway/``: the fork's native-gateway modules out of upstream's ``tui_gateway/`` (contract catalog, seam and rendered contracts).
- ``gateway_extensions``: fork gateway extension preparation and native owner registration.

Outside code imports ``agent_runtime.serve``, never this folder.
"""

__layer__ = "models"
