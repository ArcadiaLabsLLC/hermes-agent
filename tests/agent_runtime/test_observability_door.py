"""What a consumer gets through ``agent_runtime.observability``, the feature's one door.

Each test reads the door only; a chat-turn module is imported just to arm a fixture the way the turn
arms it. Each carries the mutation that turns it red (``tests/mutation_claims.json``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import threading
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]


def _run_fresh(script: str, tmp_path: Path) -> dict:
    """``script`` in a fresh interpreter at the repo root; its last stdout line is JSON."""

    env = {**os.environ, "HERMES_HOME": str(tmp_path / "home"), "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-c", textwrap.dedent(script)], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


# MUTATION: the door imports health eagerly (``import agent_runtime.observability.health`` after its
# ``__getattr__``) -> the bare import already holds health.
def test_the_door_loads_a_module_only_when_its_name_is_read(tmp_path):
    seen = _run_fresh("""
        import json, sys
        import agent_runtime.observability as door
        mine = lambda: {m for m in sys.modules if m.startswith("agent_runtime.observability.")}
        at_import = sorted(mine())
        door.build_observability
        print(json.dumps({"at_import": at_import, "after_read": sorted(mine())}))
    """, tmp_path)

    assert seen["at_import"] == []
    # health and the one module health itself imports (its incident kinds); nothing else of the feature.
    assert seen["after_read"] == ["agent_runtime.observability.health", "agent_runtime.observability.incidents"]


# MUTATION: delete the ``_run_request_sent(agent, window)`` call in ``phase_trace_for`` -> the held persist
# never runs at request_sent.
def test_request_sent_runs_the_turns_held_persist_then_its_held_title_upgrade():
    from agent_runtime.observability import SendWindow, phase_trace_for
    from agent_runtime.prewarmed_system_prompt import defer_prewarmed_turn_persist
    from agent_runtime.title_upgrade_defer import TRACED_API_MODE, hold_title_upgrade

    ran: list[str] = []
    agent = SimpleNamespace(session_id="s-door")
    assert defer_prewarmed_turn_persist(agent, "prewarmed prompt", lambda: ran.append("persist"))
    upgrade = threading.Thread(target=lambda: ran.append("title"), daemon=True)
    assert hold_title_upgrade(upgrade, {"api_mode": TRACED_API_MODE})
    agent._deferred_title_upgrade = upgrade
    window = SendWindow()

    # httpcore's "request body sent" event, the one the trace maps to request_sent.
    phase_trace_for(agent, None, window)("http11.send_request_body.complete", None)
    if upgrade.ident is not None:  # started only by the request_sent listener
        upgrade.join(timeout=10)

    assert ran == ["persist", "title"]
    assert window.persist_ms is not None


# MUTATION: drop the ``run.tool.`` prefix rule from health's ``_RULED_EVENT_KINDS`` -> the tool event is a
# plain ``event`` titled by its type.
def test_the_health_envelope_labels_a_tool_call_and_a_delivery():
    from agent_runtime.observability import build_observability
    from agent_runtime.vocabulary import Event

    def event(kind: str, payload: dict) -> Event:
        return Event(ts=datetime.now(UTC), type=kind, task_id=None, run_id=None, persona_id=None, payload=payload)

    envelope = build_observability(runs=[], incidents=[], events=[
        event("run.tool.completed", {"tool_name": "grep"}),
        event("packet.recorded", {"packet_type": "delivery"}),
    ])
    tool, delivery = envelope["recent_events"]

    assert (tool["display_kind"], tool["display_title"]) == ("tool_call", "Tool grep")
    assert delivery["display_kind"] == "delivery"


# MUTATION: remove the ``arm_summary_usage`` import and call from the eternia-harness plugin's ``register``
# -> nothing in the process imports summary_call_usage, so no listener reads the summary's usage. (Removing
# only the call is not a kill: reading the name off the plugin door imports the module, which arms itself.)
def test_a_summary_calls_usage_reaches_the_ledger_once_the_plugin_is_loaded(tmp_path):
    seen = _run_fresh("""
        import importlib.util, json, sys
        from pathlib import Path
        from types import SimpleNamespace

        import httpx

        spec = importlib.util.spec_from_file_location(
            "eternia_harness_door_test", Path("plugins/eternia-harness/__init__.py"))
        plugin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(plugin)

        class Ctx:  # accepts every register_* call the plugin makes
            def __getattr__(self, _name):
                return lambda *a, **k: SimpleNamespace(dispose=lambda: None)

        plugin.register(Ctx())

        from agent.context_compressor import MAX_ITERATIONS_SUMMARY_REQUEST
        from agent_runtime.observability import install_transport_phase_trace
        from agent_runtime.usage_ledger import bind_usage_ledger

        usage = {"prompt_tokens": 1990, "completion_tokens": 10, "total_tokens": 2000}
        body = json.dumps({"choices": [], "usage": usage}).encode()
        http = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, stream=httpx.ByteStream(body),
                                           headers={"content-type": "application/json"})))
        agent = SimpleNamespace(provider="custom", api_mode="chat_completions", session_id="s-door")
        install_transport_phase_trace(agent, SimpleNamespace(_client=http))
        with bind_usage_ledger() as rows:
            http.post("https://provider.invalid/v1/chat/completions", json={
                "model": "m", "messages": [{"role": "user", "content": MAX_ITERATIONS_SUMMARY_REQUEST}]}).json()
        print(json.dumps({"rows": rows}))
    """, tmp_path)

    [row] = seen["rows"]
    assert (row["prompt_tokens"], row["output_tokens"]) == (1990, 10)
