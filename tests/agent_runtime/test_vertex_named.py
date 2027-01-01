"""Google Vertex is found by every setting the original goes by, and its library is loaded only then."""

from __future__ import annotations

import json
import os
import subprocess
import sys

# In a program of its own: what is loaded is the whole point. Each case is upstream's answer beside ours.
_VERTEX = """
import json, os, sys
from hermes_cli import model_switch_providers as picker
from hermes_cli.providers import HERMES_OVERLAYS
from agent_runtime.providers import ask_vertex_only_where_it_is_named
theirs = picker._overlay_has_env_creds
ask_vertex_only_where_it_is_named(picker)
ask_vertex_only_where_it_is_named(picker)
ours, overlay = picker._overlay_has_env_creds, HERMES_OVERLAYS["vertex"]
assert ours.__wrapped__ is theirs
home, key = os.environ["HERMES_HOME"], os.environ["KEY_FILE"]
CASES = {"nothing": {}, "a key file": {"VERTEX_CREDENTIALS_PATH": key}, "Google's own name": {
    "GOOGLE_APPLICATION_CREDENTIALS": key}, "a key file that is gone": {"VERTEX_CREDENTIALS_PATH": key + "gone"},
    "a project": {"VERTEX_PROJECT_ID": "p"}, "a blank project": {"VERTEX_PROJECT_ID": " "}, "config": {}}
told = {}
for name, env in CASES.items():
    with open(os.path.join(home, "config.yaml"), "w") as file:
        file.write("vertex: {project_id: p}\\n" if name == "config" else "vertex: {region: global}\\n")
    os.environ.update(env)
    sys.modules.pop("agent.vertex_adapter", None)
    answer = ours("google-vertex", "vertex", overlay, os.environ.get)
    told[name] = [answer, "agent.vertex_adapter" in sys.modules, theirs("google-vertex", "vertex", overlay, os.environ.get)]
    for one in env:
        del os.environ[one]
print(json.dumps(told))
"""


def _alone(code, tmp_path, **env):
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                          env={**os.environ, "HERMES_HOME": str(tmp_path), **env})
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.splitlines()[-1])


def test_vertex_is_found_by_each_setting(tmp_path):
    (tmp_path / "key.json").write_text("{}")
    told = _alone(_VERTEX, tmp_path, KEY_FILE=str(tmp_path / "key.json"))
    set_up = {"a key file", "Google's own name", "a project", "config"}
    assert told == {name: [name in set_up] * 3 for name in told} and len(told) == 7
