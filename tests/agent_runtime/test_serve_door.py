"""The serve door: a connection that subscribes through it hears a store write, and its event read pages the log.

Row RT-PKG-THE-SERVE-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR. Everything is reached through ``agent_runtime.serve``
only, as Eternia's calls reach the serve; the subscribe runs in a fresh interpreter so nothing else in the run
has loaded the push for it.
"""

from __future__ import annotations

import json
import subprocess
import sys

_SUBSCRIBE_THEN_WRITE = """
import json, time
import agent_runtime.rpc_methods  # the serve process registers every RPC family at start-up
from agent_runtime.serve import LISTS_CHANGED_METHOD
from agent_runtime.serve_methods import RpcContext, serve_rpc
from agent_runtime.store import WorkspaceStore
from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, RpcCaller, ServeScope, serve_scope_bound

frames = []
context = RpcContext(connection_key="door", transport="socket", emit=frames.append,
                     caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key="door", transport="socket"))
with serve_scope_bound(ServeScope("door")):  # a serve answers every call inside its own scope
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.lists.subscribe", "params": {}},
                                     context)
    workspace = WorkspaceStore().create(name="Door")
    until = time.monotonic() + 10  # the notice is read off the event log
    while not any(f.get("method") == LISTS_CHANGED_METHOD for f in frames) and time.monotonic() < until:
        time.sleep(0.02)
print(json.dumps({"reply": reply.get("result"), "id": workspace.id,
                  "heard": [f["params"] for f in frames if f.get("method") == LISTS_CHANGED_METHOD]}))
"""


def test_a_subscriber_hears_a_workspace_created_through_the_door(isolate_agent_runtime_root):
    """KILLING MUTATION (seen red): the follower not started by the subscribe -> nothing heard."""

    run = subprocess.run([sys.executable, "-c", _SUBSCRIBE_THEN_WRITE], capture_output=True, text=True, timeout=90)
    assert run.returncode == 0, run.stderr
    answer = json.loads(run.stdout.strip().splitlines()[-1])
    assert answer["reply"] == {"subscribed": True}
    assert [(n["kind"], n["workspace_id"], n["change"]) for n in answer["heard"]] == [
        ("workspaces", answer["id"], "workspace.created")]


def test_the_event_read_refuses_an_unknown_kind_and_pages_from_the_tail(isolate_agent_runtime_root):
    """KILLING MUTATION (seen red): ``_types_param`` accepting any kind -> no ``unknown_event_type`` refusal."""

    from agent_runtime.serve_methods import serve_rpc

    def call(params: dict) -> dict:
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": "runtime.events.after",
                                         "params": params})

    refused = call({"types": ["not.a.kind"]})
    assert refused["error"]["data"]["reason"] == "unknown_event_type"
    page = call({})["result"]
    assert page["events"] == [] and page["at_tail"] is True and page["next_cursor"]
