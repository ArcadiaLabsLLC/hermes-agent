"""An owner of Eternia's chats starts on the generated catalog; pydantic's models of the wire load for whoever asks for
one, once (``contract_seam.wait_with_the_models``, ``gateway_extensions._connectors_when_asked``). In a process of its
own: it takes modules out of ``sys.modules``."""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

OWNER = """
import json, sys
from agent_runtime.serve_methods import wait_with_the_models
wait_with_the_models()
said = {}
loaded = lambda: "tui_gateway.contracts.connectors" in sys.modules
from tui_gateway import server
from tui_gateway.contracts import registry
from tui_gateway.contracts.registry import METHODS, canonical_param_problems
from tui_gateway.contracts.canonical_hello import MAX_HELLO_SESSIONS
said["unknown key"] = server.handle_request({"id": 1, "method": "session.create", "params": {"zz": 1}})["error"]["code"]
said["after the start"] = loaded()
asked = server._methods["connectors.tools"]
said["answer"] = server.handle_request({"id": 2, "method": "connectors.tools", "params": {}})["error"]["code"]
said["after the call"] = loaded()
said["its own now"] = server._methods["connectors.tools"] is not asked
from tui_gateway.contracts.connectors import ConnectorToolsParams
import tui_gateway.contracts as package
said["one of a name"] = package.connectors.ConnectorToolsParams is ConnectorToolsParams
said["registry"] = package.registry.METHODS["connectors.tools"].params is ConnectorToolsParams
print("SAID" + json.dumps(said), file=sys.__stdout__)
"""


def test_the_wires_models_load_at_the_first_connector_call_and_once(tmp_path):
    ran = subprocess.run([sys.executable, "-c", OWNER], cwd=REPO, capture_output=True, text=True, timeout=60,
                         env={**os.environ, "HERMES_HOME": str(tmp_path)})
    line = next((line for line in ran.stdout.splitlines() if line.startswith("SAID")), None)
    assert line, ran.stderr[-2000:]
    said = json.loads(line[4:])
    assert said == {"answer": 4000, "unknown key": 4000, "after the start": False, "after the call": True, "its own now": True,
                    "one of a name": True, "registry": True}
