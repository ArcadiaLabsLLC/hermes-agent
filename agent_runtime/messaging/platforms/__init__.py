"""The platforms part of the messaging feature: the Telegram bridge (p10-messaging).

- ``models.py``: the messaging vocabularies: the platforms the fork carries and every refusal, as enums.
- ``bindings.py``: platform chat to persona instance bindings, a pointer and never a session.
- ``operators.py``: who may talk to the runtime from a platform, failing closed.
- ``credentials.py``: the platform bot tokens, one file behind the host-store seam.
- ``refused.py``: the last platform users the bridge refused as strangers.
- ``rpc.py``: the ``runtime.messaging.*`` verbs over the messaging stores.
- ``status_feed.py``: the settled messaging lane and its connection-scoped status feed.
- ``transport.py``: the ``Transport`` protocol every platform transport implements, and its values.
- ``upstream_adapter_transport.py``: an upstream platform adapter behind the fork's ``Transport``.
- ``bridge.py``: turns a platform message into a queued turn of a bound persona instance and sends the reply back.
- ``approvals.py``: shows an exec approval on a bound root to the operator as a platform card.
- ``serve_lane.py``: the bridge as a serve lane, reconciled per tick.

Outside code imports ``agent_runtime.messaging``, never this folder.
"""

__layer__ = "models"
