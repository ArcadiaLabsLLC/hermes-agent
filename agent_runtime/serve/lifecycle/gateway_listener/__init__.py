"""Live gateway control for the desktop socket owner.

- ``policy``: decides whether a running LAN listener may keep its address when the requested one changes, and
  names a bind failure (address in use, unavailable, socket error).
- ``publication``: publishes each listener generation to discovery, paired peers and local watchers, one ordered
  outbox per connection, and builds the gateway block.
- ``reconciler``: starts, re-binds and stops the desktop serve's LAN gateway listener to match the saved listen
  and access settings, retrying a failed bind.
"""

from .reconciler import GatewayListener

__layer__ = "lanes"
__all__ = ["GatewayListener"]
