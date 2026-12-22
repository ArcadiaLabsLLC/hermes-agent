"""A person places an agent and writes to it at once: the empty chat it came with answers, though the session owner was
still starting. The owner is a real gateway in a process of its own; this process is the serve."""

from __future__ import annotations

import itertools
import json
import os
from pathlib import Path

import pytest

from agent_runtime.agents import perform_agent_place
from agent_runtime.serve.lifecycle.gateway_attach import attach_session_owner
from tests.agent_runtime.test_agent_create_service import _params, _seed_workspace
from tests.agent_runtime.test_authority_client import start_owner  # noqa: F401  (fixture)
from tests.agent_runtime.test_authority_turn_policy import persona_turns  # noqa: F401  (fixture)
from tests.serve_authority import authorized_verb

pytestmark = pytest.mark.timeout(120)  # a gateway process starts, the one thing a recorded answer cannot stand for


def _written(attached, profile, chat):
    """Eternia's first message to *chat*, on the one socket it holds: it names the agent's profile in each call."""
    from hermes_cli.gateway_client import GATEWAY_WS_TICKET_PREFIX
    from websockets.sync.client import connect

    with connect(attached["url"], subprotocols=[attached["protocol"], GATEWAY_WS_TICKET_PREFIX + attached["ticket"]],
                 max_size=None) as socket:
        ids = itertools.count(1)

        def rpc(method, **params):
            asked = next(ids)
            socket.send(json.dumps({"jsonrpc": "2.0", "id": asked, "method": method,
                                    "params": {"profile": profile, "session_id": chat, **params}}))
            while (reply := json.loads(socket.recv(timeout=60))).get("id") != asked:
                pass
            return reply

        for reply in (rpc("session.resume"), rpc("prompt.submit", text="hello there", submission_id="first")):
            assert "result" in reply, reply


def test_a_new_agent_answers_its_first_message(start_owner, persona_turns, monkeypatch, tmp_path):  # noqa: F811
    """Its profile is there only once the owner has listed them, and the note of it reached nobody. MUTATION: skip
    ``_serve_every_profile`` in ``_host_ticket`` and the owner refuses the message until its own next look, red."""
    from gateway import control_socket
    from tests._downstream.load_wait import wait_for

    held, model, persona = persona_turns
    root = Path(os.environ["HERMES_HOME"])
    monkeypatch.setenv("HERMES_HEAD_HOME", str(root))  # as Eternia starts both
    _seed_workspace()
    placed = authorized_verb(perform_agent_place, "runtime.agent.place")(_params(persona_id=persona.id)).result
    held.home.rename(tmp_path / "not-there-yet")
    start_owner()
    (tmp_path / "not-there-yet").rename(held.home)

    _written(attach_session_owner(root), held.home.name, placed["default_chat_session_id"])
    assert "hello there" in str(wait_for(lambda: model.requests, 60)[0]["messages"][-1])
    monkeypatch.setattr(control_socket, "rescan_gateway_profiles", lambda *_a, **_k: pytest.fail("it serves them all"))
    attach_session_owner(root)
