"""The ``speech`` door, from its consumers' end: the serve's ``runtime.speech.*`` methods and a phone build.

Killing mutations (each watched red):
* ``rpc_methods/speech.py::_service`` building a ``SpeechService()`` when the context has none -> the
  no-serve case answers instead of refusing;
* the door importing ``agent_runtime.speech.service`` eagerly -> the phone case.
"""

from __future__ import annotations

import subprocess
import sys

from agent_runtime.serve_methods import RpcContext, handle_request


def test_a_speech_call_with_no_serve_behind_it_is_refused_not_served_by_a_process_wide_service():
    frame = handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.speech.status", "params": {}},
                           RpcContext(connection_key="conn-a", transport="socket"))
    assert frame["error"]["data"]["reason"] == "service_unavailable", frame


def test_importing_the_door_loads_no_speech_service_so_a_phone_build_can_drop_it():
    probe = ("import sys, agent_runtime.speech as door, agent_runtime.rpc_methods.speech; "
             "door.SpeechRefused; print(sorted(m for m in sys.modules if m.startswith('agent_runtime.speech.')))")
    loaded = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True).stdout
    assert loaded.strip() == "['agent_runtime.speech.contract']", loaded
