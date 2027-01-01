"""Lane h5-boot: fork modules on every hermes boot path do not import what only a live turn uses.

Subprocess probes, because the property is what a FRESH interpreter imports; this test
session has the deferred modules in ``sys.modules`` many times over.

* ``httpx`` (~120 ms with its CLI extras: click, rich, pygments) was imported at module
  scope by ``agent_runtime/observability/stream_gap_receipt.py`` to subclass ``httpx.SyncByteStream``.
  The chat history imported that module only for
  ``REASONING_USAGE_STEP``, so ``hermes harness status`` and the serve's import-to-ready
  paid it. The subclass is now built on the first response
  (``_timed_byte_stream_class``). Killing mutation: restore the module-scope
  ``import httpx`` — ``test_receipt_readers_do_not_import_httpx`` goes red.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _imported(modules: list[str], probe: list[str], tmp_path: Path) -> dict[str, bool]:
    """Import ``modules`` in a fresh interpreter; report which ``probe`` names it loaded."""

    script = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(PROJECT_ROOT)!r})\n"
        + "".join(f"import {name}\n" for name in modules)
        + f"print(json.dumps({{n: n in sys.modules for n in {probe!r}}}))\n"
    )
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HERMES_HOME": str(home), "HERMES_AGENT_RUNTIME_ROOT": str(home / "runtime")}
    env.pop("HERMES_HEAD_HOME", None)
    proc = subprocess.run([sys.executable, "-c", script], cwd=str(PROJECT_ROOT), env=env,
                          capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_receipt_readers_do_not_import_httpx(tmp_path):
    seen = _imported(
        ["agent_runtime.observability.stream_gap_receipt", "agent_runtime.chat_history.messages"],
        ["httpx", "agent_runtime.observability.stream_gap_receipt"],
        tmp_path,
    )
    assert seen == {"httpx": False, "agent_runtime.observability.stream_gap_receipt": True}


def test_timed_byte_stream_is_still_an_httpx_sync_stream():
    import httpx

    from agent_runtime.observability.stream_gap_receipt import _timed_byte_stream_class

    timed = _timed_byte_stream_class()
    assert issubclass(timed, httpx.SyncByteStream)
    assert _timed_byte_stream_class() is timed  # one class, so the isinstance re-wrap guard holds


_WHO_BRINGS_IT = """
import io, json, sys, traceback
sys.path.insert(0, ROOT)
WATCHED, brought = WATCH, {}
def importing(event, args):
    if event == "import" and args[0] in WATCHED and args[0] not in brought:
        brought[args[0]] = [f"{at.filename[len(ROOT) + 1:]}:{at.lineno}" for at in traceback.extract_stack()
                            if at.filename.startswith(ROOT)][-4:]
sys.addaudithook(importing)
def held(*names):
    return {name: brought.get(name) for name in names if name in sys.modules}
"""


def _fresh(code: str, watch: tuple[str, ...], tmp_path: Path) -> dict:
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "HERMES_HOME": str(home), "HERMES_AGENT_RUNTIME_ROOT": str(home / "runtime")}
    env.pop("HERMES_HEAD_HOME", None)
    script = f"ROOT, WATCH = {str(PROJECT_ROOT)!r}, {watch!r}\n" + _WHO_BRINGS_IT + code
    ran = subprocess.run([sys.executable, "-c", script], cwd=str(PROJECT_ROOT), env=env, capture_output=True,
                         text=True, timeout=25, check=False)
    assert ran.returncode == 0, ran.stderr[-3000:]
    return json.loads(ran.stdout.strip().splitlines()[-1])


def test_a_serve_that_listed_and_described_an_agent_holds_no_tool_engine(tmp_path):
    """57 MB in a process that runs no turn (2026-12-31). MUTATION: call ``registered_tool_tokens`` in
    ``resolve_tool_visibility`` and this names its file. About 4 s: a fresh process's imports are what it checks."""
    said = _fresh("""
import threading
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
    yield json.dumps({"op": "shutdown"}) + "\\n"
out = Out()
serve_loop(asked(), out)
answers = {f["id"]: f for f in map(json.loads, out.getvalue().splitlines()) if "result" in f}
print(json.dumps({"tools": answers["runtime.persona.get"]["result"]["persona"]["tool_count"], "held": held(*WATCHED)}))
""", ("tools.schemas", "run_agent", "mcp", "fastapi", "openai", "anthropic", "httpx", "snowballstemmer",
      "gateway.platforms._shared", "terminal_backends.process_registry", "approval.gate", "hermes_plugins.web__exa"), tmp_path)
    assert said["tools"] > 0 and said["held"] == {}


def test_the_tool_engine_loads_without_the_mcp_or_anthropic_library(tmp_path):
    """What every chat owner loads before its first chat. MUTATION: import ``interactive_login`` at the top of
    ``tools/connectors/mcp_oauth.py`` again and this names it. About 4 s, as above."""
    said = _fresh("import gateway.run, run_agent\nprint(json.dumps(held(*WATCHED)))\n",
                  ("mcp", "anthropic"), tmp_path)
    assert said == {}
