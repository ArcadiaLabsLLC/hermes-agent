"""What each Hermes program loads in a bare start, and who brings a package in.

    python scripts/loaded_code.py serve|chat [PACKAGE ...]

Starts that program in a process and a home of its own and prints its account
(``agent_runtime/observability/loaded_code.py``) as JSON. For each PACKAGE named and loaded, ``brought`` is the chain of
our tree's lines that imported it first. ``tests/tooling/test_loaded_code.py`` is the gate over the same two starts.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_WATCH = """
import io, json, sys, traceback
sys.path.insert(0, ROOT)
brought = {}
def importing(event, args):
    if event == "import" and args[0] in WATCHED and args[0] not in brought:
        brought[args[0]] = [f"{at.filename[len(ROOT) + 1:]}:{at.lineno}" for at in traceback.extract_stack()
                            if at.filename.startswith(ROOT)][-6:]
sys.addaudithook(importing)
said = {}
"""
_ACCOUNT = """
from agent_runtime.observability import what_is_loaded
print(json.dumps({**what_is_loaded(), **said, "brought": {name: brought.get(name) for name in WATCHED if name in sys.modules}}))
"""
#: A serve started as Eternia starts it, that listed and described an agent (``standing``: the threads it then has); and
#: what a chat process loads before its first chat.
STARTS = {"serve": """
import os, threading
from agent_runtime.chat_tools import enable_selective_load
from agent_runtime.serve_process import serve_loop
enable_selective_load()
described = threading.Event()
class Out(io.StringIO):
    def write(self, text):
        if '"result"' in text and '"runtime.persona.get"' in text:
            described.set()
        return super().write(text)
def asked():
    for method, params in (("runtime.persona.list", {}), ("runtime.persona.get", {"persona_id": "neko_supervisor"})):
        yield json.dumps({"jsonrpc": "2.0", "id": method, "method": method, "params": params}) + "\\n"
    described.wait(20)
    said["standing"] = sorted(thread.name for thread in threading.enumerate())
    yield json.dumps({"op": "shutdown"}) + "\\n"
out = Out()
serve_loop(asked(), out, service=True, socket_lane=True, parent_pid=os.getppid())
answers = {f["id"]: f for f in map(json.loads, out.getvalue().splitlines()) if "result" in f}
said["tools"] = answers["runtime.persona.get"]["result"]["persona"]["tool_count"]
""", "chat": "import gateway.run, run_agent\n"}


def account(program: str, watched: tuple[str, ...], home: Path) -> dict:
    """The account of one bare start of *program*, with ``brought``: the chain of each of *watched* that it holds."""
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HERMES_HOME": str(home), "HERMES_AGENT_RUNTIME_ROOT": str(home / "runtime")}
    env.pop("HERMES_HEAD_HOME", None)
    code = f"ROOT, WATCHED = {str(ROOT)!r}, {tuple(watched)!r}\n{_WATCH}{STARTS[program]}{_ACCOUNT}"
    # A serve's first start in a home loads each plugin once to write down what it registers; the ordinary start is the next.
    for _start in range(2 if program == "serve" else 1):
        ran = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60,
                             check=False)
        if ran.returncode:
            raise RuntimeError(ran.stderr[-3000:])
    return json.loads(ran.stdout.strip().splitlines()[-1])


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in STARTS:
        raise SystemExit(__doc__)
    with tempfile.TemporaryDirectory(prefix="loaded-code-") as tmp:
        print(json.dumps(account(sys.argv[1], tuple(sys.argv[2:]), Path(tmp) / "home"), indent=1))
