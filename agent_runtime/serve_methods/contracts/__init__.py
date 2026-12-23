"""Which gateway contract registry this process validates its wire against.

A namespace for the modules; the package exports nothing.

- ``contract_seam``: which gateway contract registry this process validates its wire against
  (``tui_gateway.pydantic_contracts``): pydantic's models on desktop, the generated catalog on the phone and in a
  conversation worker (``use_catalog_in_this_process``); ``gateway_contracts`` reads through the switch.
- ``contract_catalog``: the generated catalog as a registry, with a pure-Python validator that checks a frame's shape
  (unknown and missing keys), not value types.
- ``contract_catalog_data``: the gateway's wire contracts as plain data, generated from the pydantic models by
  ``scripts/gen_contract_catalog.py``; never edited by hand.

Outside code imports ``agent_runtime.serve_methods``, never this folder.
"""

__layer__ = "models"
