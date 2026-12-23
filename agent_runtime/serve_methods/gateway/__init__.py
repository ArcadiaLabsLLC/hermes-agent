"""The fork's native-gateway modules, out of upstream's ``tui_gateway/`` (lane pb-192).

A namespace for the modules; the package exports nothing.

- ``rendered_contracts``: renders the contracts ``tui_gateway.contracts`` declares into the plain-data form the
  generator writes. The contract switch and the generated catalog it reads live in ``contracts/``.
- ``gateway_extensions``: fork gateway extension preparation and native owner registration.
"""

__layer__ = "wiring"
