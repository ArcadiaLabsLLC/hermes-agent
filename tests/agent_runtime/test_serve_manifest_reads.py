"""What Eternia reads off a real serve's greeting instead of keeping its own copy.

Rows RT-FU-ETERNIA-READS-THE-PERMISSION-MODES-HERMES-OFFERS-WITH-ONE-CALL and
RT-FU-ETERNIA-READS-THE-IMAGE-ATTACHMENT-LIMITS-HERMES-ACCEPTS-FROM-THE-SERVE-MANIFEST:
the modes a person may pick and the pictures a chat accepts ride ``hello_ok["rpc"]``
on the socket, and a send over each published picture limit is refused with it.
"""

from __future__ import annotations

from tests.agent_runtime.test_serve_socket_lane import client, running_serve


def test_the_greeting_names_the_permission_modes_a_person_may_pick_in_hermes_order(isolate_agent_runtime_root):
    """Killing mutation: publish a hand-typed list without ``bounded`` -> red."""

    with running_serve() as handle, client(handle) as (_connection, hello_ok):
        modes = hello_ok["rpc"]["permission_modes"]

    assert modes == ["talk_only", "profile_default", "bounded", "read_only", "unbounded"]
