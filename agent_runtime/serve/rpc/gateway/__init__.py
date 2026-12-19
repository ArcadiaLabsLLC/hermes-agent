"""The fork's native-gateway modules, out of upstream's ``tui_gateway/`` (lane pb-192).

A namespace for the modules; the package exports nothing.

- ``contract_seam``: picks which contract registry the gateway validates its wire against: pydantic's models on
  desktop, or the generated plain-data catalog on the phone.
- ``contract_catalog``: the generated catalog as a registry, with a pure-Python validator that checks a frame's
  shape (unknown and missing keys), not value types.
- ``contract_catalog_data``: the gateway's wire contracts as plain data, generated from the pydantic models; never
  edited by hand.
- ``rendered_contracts``: renders the contracts ``tui_gateway.contracts`` declares into the plain-data form the
  generator writes.
"""

__layer__ = "wiring"
