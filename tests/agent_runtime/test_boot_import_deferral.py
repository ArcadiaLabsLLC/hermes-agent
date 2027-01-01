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


def test_the_approval_rules_are_hung_before_anyone_can_ask(tmp_path):
    """Eternia's plugin has registered and the gate is not loaded; whichever way it loads then, each step is ours.
    An import under way in another thread: registration returns when it has ended and the steps are ours, both where
    that thread has only found the file and where it is half through it. A step upstream dropped: the gate never loads."""
    said = _fresh("""
import importlib, threading
from agent_runtime.plugin_doors import harness
from agent_runtime.vocabulary import forget_rebind, on_import
STEPS = ("_await_gateway_decision", "_present_with_selected_transport", "_persist_choice", "_permanent_set",
         "_session_grant_key", "is_session_yolo_enabled")
def theirs():
    import approval.gate as gate, approval.gateway_wait as wait
    return [name for name in STEPS if not hasattr(getattr(gate, name), "eternias")] + [
        name for name in STEPS[:1] if not hasattr(getattr(wait, name), "eternias")] + [
        "remote writes"] * (not hasattr(gate.detect_remote_writes, "asks_the_answer"))
def unload():
    for name in [name for name in sys.modules if name.split(".")[0] == "approval"]:
        del sys.modules[name]
def forget():
    unload()
    for module, key in (("approval.gate", "wrap_approval_answers"), ("approval.gateway_wait", "wrap_approval_answers"),
                        ("approval.gate", "remote-writes")):
        forget_rebind(module, key)
def hang():
    harness.leave_remote_writes_to_the_owners_answer()
    harness.keep_answers_where_they_were_given(ours=lambda: True, mode_since=str)
class Slow:
    def __init__(self, name): self.name, self.at = name, threading.Event()
    def find_spec(self, name, path=None, target=None):
        if name == self.name and not self.at.is_set():
            spec = importlib.machinery.PathFinder.find_spec(name, path)
            self.at.set(); threading.Event().wait(.3)
            return spec
from hermes_cli.plugins import discover_plugins, get_plugin_manager
discover_plugins()
said = {"registered": get_plugin_manager()._plugins["eternia-harness"].enabled, "loaded": held("approval.gate", "approval.gateway_wait")}
from approval.gate import is_session_yolo_enabled, _persist_choice
said["gate"] = theirs() + [f.__name__ for f in (is_session_yolo_enabled, _persist_choice) if not hasattr(f, "eternias")]
unload()
from approval.gateway_wait import _await_gateway_decision
said["wait first"] = [] if hasattr(_await_gateway_decision, "eternias") else ["the wait"]
said["wait first"] += theirs()
for name in ("approval.gate", "approval.gateway_wait", "approval.prompt"):
    forget(); slow = Slow(name); sys.meta_path.insert(0, slow)
    other = threading.Thread(target=importlib.import_module, args=("approval.gate",)); other.start(); slow.at.wait(10)
    hang(); said["during " + name] = theirs(); other.join(); sys.meta_path.remove(slow)
forget(); on_import("approval.gate", "dropped upstream", lambda gate: delattr(gate, "_persist_choice")); hang()
said["dropped"] = []
for _ in range(2):
    try: import approval.gate
    except AttributeError as gone: said["dropped"].append("_persist_choice" in str(gone) and "approval.gate" not in sys.modules)
print(json.dumps(said))
""", ("approval.gate", "approval.gateway_wait"), tmp_path)
    assert said == {"registered": True, "loaded": {}, "gate": [], "wait first": [], "during approval.gate": [],
                    "during approval.gateway_wait": [], "during approval.prompt": [], "dropped": [True, True]}
