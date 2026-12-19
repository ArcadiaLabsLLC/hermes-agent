"""Calls between your devices: the pair call, reverse lanes and the gateway hello's credential check.

The door of the fork feature ``peer_calls``: upstream code, the serve's RPC methods and every other fork feature
import only the names in ``__all__``; the modules here import the ``devices`` door, never its modules. Its modules:

- ``serve_gateway_credentials``: the gateway hello's credential kinds, as a table.
- ``pair_call/``: the one call two of your devices keep between their engines.
- ``reverse_lane/``: a computer driving a phone's engine over a lane the phone dials.
- ``dial``: one outbound handshake to a paired install (``dial_peer``), the dialler the process entry installs, and
  one ``peers join`` candidate's join hello (``peer_join_hello``).
- ``roster``: who is on a paired install, asked over the peer call on this install's behalf and cached.

The surface is exported lazily (PEP 562, :func:`agent_runtime.vocabulary.lazy_door.lazy_door`): the serve and its socket import
this door while these modules import them, so eager submodule imports here would close an import cycle. A name is
resolved from its module on every read, so a test that replaces a name on its own module is what every caller of the
door gets.
"""

from agent_runtime.vocabulary import lazy_door

#: The door itself holds only a name table; it imports nothing but the lazy-door helper (models).
__layer__ = "models"

# name -> module owning it: the single source of truth for __all__ and __getattr__.
_LAZY_EXPORTS: dict[str, str] = {
    "CallWay": "agent_runtime.peer_calls.pair_call.calls",
    "add_call_change_listener": "agent_runtime.peer_calls.pair_call.changes",
    "GRANT_LEVELS": "agent_runtime.peer_calls.reverse_lane.grants",
    "ReverseLanes": "agent_runtime.peer_calls.reverse_lane.lanes",
    "RosterRefused": "agent_runtime.peer_calls.roster",
    "fetch_peer_roster": "agent_runtime.peer_calls.roster",
    "dial_peer": "agent_runtime.peer_calls.dial",
    "peer_join_hello": "agent_runtime.peer_calls.dial",
    "admitted_device": "agent_runtime.peer_calls.serve_gateway_credentials",
    "authenticate_hello": "agent_runtime.peer_calls.serve_gateway_credentials",
    "call_lane_authenticator": "agent_runtime.peer_calls.pair_call.calls",
    "forget_accept": "agent_runtime.peer_calls.reverse_lane.accepts",
    "phone_account": "agent_runtime.peer_calls.reverse_lane.grants",
    "grant_and_offer": "agent_runtime.peer_calls.reverse_lane.offer",
    "handoff": "agent_runtime.peer_calls.reverse_lane.lanes",
    "lane_authenticator": "agent_runtime.peer_calls.reverse_lane.lanes",
    "list_accepts": "agent_runtime.peer_calls.reverse_lane.accepts",
    "record_accept": "agent_runtime.peer_calls.reverse_lane.accepts",
    "reoffer": "agent_runtime.peer_calls.reverse_lane.offer",
    "revoke_install_grants": "agent_runtime.peer_calls.reverse_lane.grants",
    "withdraw_accept": "agent_runtime.peer_calls.reverse_lane.offer",
}

__all__ = sorted(_LAZY_EXPORTS)

__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
