"""What one agent asks another while chats run on the session owner, and the answer that comes back.

The door of the fork feature ``agent-requests``: the serve, the harness CLI and the RPC methods import only the names in
``__all__``; running-work, below it, reaches it through the slot the process entry fills
(``running_work.install_owner_route``).

- ``on_owner``: sends the request, keeps its note, delivers its answer or stops it.
- ``ending``: how the request's turn ended, in the words the asking agent reads.
- ``from_peer``: a paired install's request, run here.
"""

from agent_runtime.vocabulary import lazy_door

__layer__ = "lanes"

_LAZY_EXPORTS: dict[str, str] = {name: "agent_runtime.agent_requests.on_owner" for name in (
    "chain_of_the_turn", "note_far_request", "owner_requests", "send_request", "settle_requests",
    "stop_request")}
_LAZY_EXPORTS.update({name: "agent_runtime.agent_requests.from_peer" for name in (
    "accept_peer_request", "stop_peer_request")})

__all__ = sorted(_LAZY_EXPORTS)
__getattr__ = lazy_door(__name__, _LAZY_EXPORTS)
