"""What Eternia reads off a real serve's greeting instead of keeping its own copy.

Rows RT-FU-ETERNIA-READS-THE-PERMISSION-MODES-HERMES-OFFERS-WITH-ONE-CALL and
RT-FU-ETERNIA-READS-THE-IMAGE-ATTACHMENT-LIMITS-HERMES-ACCEPTS-FROM-THE-SERVE-MANIFEST:
the modes a person may pick and the pictures a chat accepts ride ``hello_ok["rpc"]``
on the socket, and a send over each published picture limit is refused with it.
"""

from __future__ import annotations

import base64

import pytest

from agent_runtime.chat_turn import ChatTurnInvalid, normalize_chat_message

from tests.agent_runtime.test_serve_rpc_office import _read_rpc
from tests.agent_runtime.test_serve_socket_lane import client, running_serve

PNG = b"\x89PNG\r\n\x1a\n"


def _send(connection, rid: str, images: list[dict]) -> dict:
    connection.send({
        "jsonrpc": "2.0", "id": rid, "method": "runtime.chat.message",
        "params": {"turn_request_id": rid, "persona_id": "neko", "message": "hi", "images": images},
    })
    return _read_rpc(connection, rid)


def _png(size: int) -> dict:
    return {"media_type": "image/png", "data_b64": base64.b64encode(PNG + b"\0" * (size - len(PNG))).decode()}


def test_the_greeting_names_the_permission_modes_a_person_may_pick_in_hermes_order(isolate_agent_runtime_root):
    """Killing mutation: publish a hand-typed list without ``bounded`` -> red."""

    with running_serve() as handle, client(handle) as (_connection, hello_ok):
        modes = hello_ok["rpc"]["permission_modes"]

    assert modes == ["profile_default", "bounded", "read_only", "unbounded"]


def test_a_send_over_each_published_picture_limit_is_refused_with_it(isolate_agent_runtime_root):
    """Killing mutation: publish ``max_count`` one higher than ``normalize_images`` refuses -> red."""

    with running_serve() as handle, client(handle) as (connection, hello_ok):
        images = hello_ok["rpc"]["limits"]["images"]
        assert set(images) == {"max_count", "max_image_bytes", "media_types"}
        assert images["media_types"] == ["image/png", "image/jpeg"]
        small = _png(64)

        too_many = _send(connection, "count", [small] * (images["max_count"] + 1))
        gif = _send(connection, "type", [{"media_type": "image/gif", "data_b64": small["data_b64"]}])
        at_count = _send(connection, "at-count", [small] * images["max_count"])

    assert too_many["error"]["data"]["reason"] == "image_invalid"
    # A picture over ``max_image_bytes`` cannot ride one socket line (``MAX_LINE_BYTES`` is 1 MiB, row
    # RT-FU-A-CHAT-SEND-CARRYING-PICTURES-UP-TO-HERMES-PUBLISHED-LIMIT-REACHES-HERMES-OVER-THE-SOCKET), so the
    # byte limit is read at the same door the socket dispatches to.
    with pytest.raises(ChatTurnInvalid) as caught:
        normalize_chat_message({"turn_request_id": "b", "persona_id": "neko", "message": "hi",
                                "images": [_png(images["max_image_bytes"] + 1)]})
    assert caught.value.reason == "image_too_large"
    assert normalize_chat_message({"turn_request_id": "b", "persona_id": "neko", "message": "hi",
                                   "images": [_png(images["max_image_bytes"])]}).argv
    assert gif["error"]["data"]["reason"] == "image_invalid"
    # At the published count the pictures pass the door; whatever answers next is not a picture refusal.
    assert at_count.get("error", {}).get("data", {}).get("reason") not in {"image_invalid", "image_too_large"}

