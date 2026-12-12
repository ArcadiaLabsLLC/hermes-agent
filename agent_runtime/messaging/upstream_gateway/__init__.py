"""The upstream_gateway part of the messaging feature: the fork's side of upstream's messaging gateway.

- ``gateway_channel.py``: what an external gateway's ``channel`` credential may reach, and when.
- ``gateway_queue_status.py``: ``/queue-status``, answered through upstream's ``pre_gateway_dispatch``.
- ``gateway_home_receipt.py``: the typed receipt of which HERMES_HOME a gateway booted under, and why.

Outside code imports ``agent_runtime.messaging``, never this folder.
"""

__layer__ = "models"
