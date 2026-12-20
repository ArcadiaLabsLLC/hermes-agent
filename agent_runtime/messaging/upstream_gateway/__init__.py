"""The upstream_gateway part of the messaging feature: the fork's side of upstream's messaging gateway.

- ``gateway_home_receipt.py``: the typed receipt of which HERMES_HOME a gateway booted under, and why.
- ``gateway_boot.py``: the ``hermes gateway`` command's fork half: the interpreter a persisted launcher names, the
  uid guard, the boot's home receipt and the profile argument a gateway child carries.

Outside code imports ``agent_runtime.messaging``, never this folder.
"""

__layer__ = "models"
