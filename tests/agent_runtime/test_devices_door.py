"""The devices door's consumer effects that no other test pins (close-out, RT-PKG-YOUR-DEVICES-CODE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Pinned elsewhere, not repeated: a peer resolves local rows only (``test_serve_rpc_media.py::
test_the_peer_keyhole_resolves_no_remote_row_so_the_lane_cannot_chain``); a peer-directory write
reaches a subscriber with the row (``devices/test_serve_gateway_peers_rpc.py``); a stale context-file
handle saves nothing (``test_serve_rpc_context_file_write.py``).
"""

from __future__ import annotations

import pytest

from agent_runtime import chat_media, devices
from agent_runtime.serve_methods import serve_rpc
from agent_runtime.vocabulary import CALLER_PEER, STDIO_OWNER, TRANSPORT_GATEWAY, RpcCaller

pytestmark = pytest.mark.usefixtures("paired_installs")

PEER = RpcCaller(kind=CALLER_PEER, connection_key="c1", transport=TRANSPORT_GATEWAY, peer_install_id="inst_far")


@pytest.mark.parametrize(("method", "caller"), [("runtime.media.get", STDIO_OWNER), ("peer.media.get", PEER)])
def test_a_path_shaped_handle_is_refused_before_this_install_scans_its_disk(method, caller, monkeypatch):
    """Killing mutation: drop the grammar check at the top of ``device_media.resolve_media_handle`` -> the
    scope is derived for a path (``resolve_handle`` would still refuse it, after the scan), red."""

    def _explode(*_args, **_kwargs):  # pragma: no cover - must never be reached
        raise AssertionError("a path-shaped handle reached the scope derivation")

    monkeypatch.setattr("agent_runtime.device_media.media_handles.scope.build_media_scope", _explode)
    reply = serve_rpc.handle_request(
        {"jsonrpc": "2.0", "id": "m1", "method": method, "params": {"handle": "/etc/passwd"}},
        serve_rpc.RpcContext(caller=caller, transport=TRANSPORT_GATEWAY),
    )
    assert reply["error"]["data"] == {"reason": chat_media.REASON_HANDLE_INVALID}


def test_every_name_the_door_offers_resolves_from_its_module():
    """Killing mutation: point ``peer_roster`` at ``agent_runtime.devices.gateway_peers`` in the door's
    name table -> the import an RPC method makes raises, red."""

    missing = [name for name in devices.__all__ if not hasattr(devices, name)]
    assert missing == []
