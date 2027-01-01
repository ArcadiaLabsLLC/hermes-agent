"""What a fresh process has not loaded yet, and what then happens when it is loaded.

Which packages a program holds at rest is ``tests/tooling/test_loaded_code.py``'s."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_timed_byte_stream_is_still_an_httpx_sync_stream():
    import httpx

    from agent_runtime.observability.stream_gap_receipt import _timed_byte_stream_class

    timed = _timed_byte_stream_class()
    assert issubclass(timed, httpx.SyncByteStream)
    assert _timed_byte_stream_class() is timed  # one class, so the isinstance re-wrap guard holds


_WHO_BRINGS_IT = """
import importlib, io, json, sys, threading, traceback
sys.path.insert(0, ROOT)
WATCHED, brought = WATCH, {}
def importing(event, args):
    if event == "import" and args[0] in WATCHED and args[0] not in brought:
        brought[args[0]] = [f"{at.filename[len(ROOT) + 1:]}:{at.lineno}" for at in traceback.extract_stack()
                            if at.filename.startswith(ROOT)][-4:]
sys.addaudithook(importing)
class Slow:
    def __init__(self, name): self.name, self.at = name, threading.Event()
    def find_spec(self, name, path=None, target=None):
        if name == self.name and not self.at.is_set():
            spec = importlib.machinery.PathFinder.find_spec(name, path)
            self.at.set(); threading.Event().wait(.3)
            return spec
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


def test_the_approval_rules_are_hung_before_anyone_can_ask(tmp_path):
    """Eternia's plugin has registered and the gate is not loaded; whichever way it loads then, each step is ours.
    An import under way in another thread: registration returns when it has ended and the steps are ours, both where
    that thread has only found the file and where it is half through it. A step upstream dropped: the gate never loads."""
    said = _fresh("""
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


def test_the_read_names_are_hung_before_a_guard_exists(tmp_path):
    """The loop guard of an agent knows the file tools of a tool server by the names they are registered under, however
    the guard comes to load: after the registration, or in another thread while it runs. A set upstream dropped: no
    guard loads without it, so no agent starts."""
    said = _fresh("""
from agent_runtime.mcp import add_registry_spelled_filesystem_reads as hang
from agent_runtime.mcp.guardrail_names import registry_spelled_filesystem_reads as wanted
from agent_runtime.vocabulary import forget_rebind, on_import
GUARD = "agent.tool_guardrails"
def missing():
    from agent.tool_guardrails import ToolCallGuardrailConfig, ToolCallGuardrailController
    return sorted(wanted() - ToolCallGuardrailController(ToolCallGuardrailConfig.from_mapping({})).config.idempotent_tools)
def forget():
    sys.modules.pop(GUARD, None); forget_rebind(GUARD, "registry-spelled-reads")
from hermes_cli.plugins import discover_plugins, get_plugin_manager
discover_plugins()
said = {"registered": get_plugin_manager()._plugins["eternia-harness"].enabled, "loaded": held(GUARD)}
said["after"] = missing()
forget(); said["without the plugin"] = len(missing())
for name in (GUARD, "tools.results"):
    forget(); sys.modules.pop("tools.results", None)
    slow = Slow(name); sys.meta_path.insert(0, slow)
    other = threading.Thread(target=importlib.import_module, args=(GUARD,)); other.start(); slow.at.wait(10)
    hang(); said["during " + name] = missing(); other.join(); sys.meta_path.remove(slow)
forget(); on_import(GUARD, "dropped upstream", lambda guard: delattr(guard, "IDEMPOTENT_TOOL_NAMES")); hang()
try: import agent.tool_guardrails
except AttributeError as gone: said["dropped"] = "IDEMPOTENT_TOOL_NAMES" in str(gone) and GUARD not in sys.modules
print(json.dumps(said))
""", ("agent.tool_guardrails",), tmp_path)
    assert said == {"registered": True, "loaded": {}, "after": [], "without the plugin": 8,
                    "during agent.tool_guardrails": [], "during tools.results": [], "dropped": True}
