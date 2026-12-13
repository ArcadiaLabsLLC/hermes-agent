"""Recall across the own store and the workspace's shared store (plan project-slots-and-shared-chats §6, §10, row
RT-PROJECT-CHAT-RECALL-ACROSS-STORES; the workspace absorbed Projects, RT-WS-ABSORB-RETIRE-PROJECT)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from hermes_time import now

from agent_runtime.serve import serve_rpc
from agent_runtime.install_roots import paths
from agent_runtime.console import launcher_invocation
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import fold_shared_chat_folder
from agent_runtime.vocabulary import WorkerSessionState
from agent_runtime.store import WorkspaceStore
from agent_runtime.chats import recall_session_search
from agent_runtime.workspaces import set_category
from agent_runtime.workspaces import declare

T0 = "2026-10-29T10:00:00+00:00"
REPO = Path(__file__).resolve().parents[2]


def _instance(instance_id, workspace_id, name):
    PersonaInstanceStore()._write(PersonaInstance(
        id=instance_id, persona_id="dev", role="dev", display_name=name, profile_id=None,
        runtime_root=str(paths.store_root()), state=WorkerSessionState.IDLE, workspace_id=workspace_id, updated_at=now()))


@pytest.fixture
def world(tmp_path):
    from persistence_assembly import open_persistence, profile_scope
    from tests.fixtures.storage_seed import seed_messages, seed_session

    workspace = WorkspaceStore().create(name="Eternia").id
    declare(workspace, [{"name": "launcher", "repo": {"clone_url": "https://example.com/l.git"}}], issued_at=T0,
            machine="m")
    set_category(workspace, "chats", slot="launcher", subpath=None, shared=True, issued_at=T0)
    _instance("personainst_me", workspace, "Me")
    _instance("personainst_alice", workspace, "Alice")
    folder = tmp_path / "chats" / "chat_s"
    folder.mkdir(parents=True)
    (folder / "nekwo-ubuntu24.base.jsonl").write_text(json.dumps({
        "turn_uid": "u1", "seq": 1, "role": "user", "ts": 100.0, "content": "the pineapple deploy runbook",
        "author": {"persona_instance_id": "personainst_alice", "machine_id": "nekwo-ubuntu24"}}) + "\n",
        encoding="utf-8")
    fold_shared_chat_folder(workspace, tmp_path / "chats")
    with open_persistence(profile_scope()) as own:
        seed_session(own, "own_old", "harness")
        seed_messages(own, "own_old", {"role": "user", "content": "my pineapple notes"})
        seed_session(own, "cur", "harness")
        seed_messages(own, "cur", {"role": "user", "content": "pineapple in the current chat"})
    # A worker recall DB with no db_path falls back to the home's store.
    return SimpleNamespace(workspace_id=workspace)


def _search(own, **kwargs):
    with launcher_invocation("operator", "cur", "turn-1", persona_instance_id="personainst_me"):
        return json.loads(recall_session_search(db=own, current_session_id="cur", **kwargs))


def _recall(enabled):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "t", "method": "runtime.persona.instance.recall.set",
                                      "params": {"persona_instance_id": "personainst_me", "enabled": enabled,
                                                 "issued_at": T0}})
    # RT-WS-RECALL-RENAME-S4-DROP-REPLY-KEY: the reply (the slots.show shape) answers the new key only.
    # KILLING MUTATION: put ``recall_shared_projects`` back in ``show_instance_slots`` → both asserts red.
    assert reply["result"]["recall_shared_workspaces"] is enabled
    assert "recall_shared_projects" not in reply["result"]
    shown = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "s", "method": "runtime.persona.instance.slots.show",
                                      "params": {"persona_instance_id": "personainst_me"}})["result"]
    assert shown["recall_shared_workspaces"] is enabled and "recall_shared_projects" not in shown


def test_with_the_switch_off_a_shared_hit_never_appears(world):
    found = _search(world, query="pineapple")
    assert [r["session_id"] for r in found["results"]] == ["own_old"]
    assert _search(world, session_id=f"@workspace:{world.workspace_id}/chat_s")["success"] is False


def test_with_the_switch_on_the_shared_hit_appears_labelled_by_its_author(world):
    _recall(True)
    found = _search(world, query="pineapple")
    by_session = {r["session_id"]: r for r in found["results"]}
    assert set(by_session) == {"own_old", "chat_s"}  # the own current lineage stays excluded
    assert found["results"][0]["session_id"] == "own_old"  # own store first on a tie of rank
    shared = by_session["chat_s"]
    link = f"@workspace:{world.workspace_id}/chat_s"
    assert shared["shared_from"] == {"workspace": "Eternia", "workspace_id": world.workspace_id, "author": "Alice",
                                     "machine": "nekwo-ubuntu24"}
    assert shared["link"] == link
    assert shared["shared_label"] == "— Alice's agent, on nekwo-ubuntu24"
    read = _search(world, session_id=link)
    assert read["mode"] == "read" and read["messages"][0]["content"] == "the pineapple deploy runbook"
    anchor = read["messages"][0]["id"]
    scroll = _search(world, session_id=link, around_message_id=anchor)
    assert scroll["mode"] == "scroll" and scroll["messages"][0]["id"] == anchor


def test_a_workspace_whose_chats_stop_sharing_drops_out_of_recall(world):
    _recall(True)
    set_category(world.workspace_id, "chats", slot="launcher", subpath=None, shared=False,
                 issued_at="2026-10-29T11:00:00+00:00")
    assert [r["session_id"] for r in _search(world, query="pineapple")["results"]] == ["own_old"]


@pytest.mark.parametrize(("recall_enabled", "sharing"), [(True, True), (False, True), (True, False)])
def test_operator_turn_recalls_only_the_instances_enabled_workspace(world, tmp_path, recall_enabled, sharing):
    """Read the tool results the next model request actually receives on an operator turn."""
    from hermes_constants import get_hermes_home
    from tests.e2e.core.history._helpers import NO_BACKGROUND_REVIEW, OFFLINE_CONFIG
    from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall, write_hermes_home

    other = WorkspaceStore().create(name="Other team").id
    declare(other, [{"name": "other", "repo": {"clone_url": "https://example.com/other.git"}}],
            issued_at=T0, machine="m")
    set_category(other, "chats", slot="other", subpath=None, shared=True, issued_at=T0)
    folder = tmp_path / "other-chats" / "other_session"
    folder.mkdir(parents=True)
    (folder / "other-machine.base.jsonl").write_text(json.dumps({
        "turn_uid": "u2", "seq": 1, "role": "user", "ts": 101.0, "content": "pineapple orchard schedule",
        "author": {"persona_instance_id": "other_teammate", "machine_id": "other-machine"},
    }) + "\n", encoding="utf-8")
    assert fold_shared_chat_folder(other, folder.parent)["sessions"] == ["other_session"]
    _recall(recall_enabled)
    if not sharing:
        set_category(world.workspace_id, "chats", slot="launcher", subpath=None, shared=False,
                     issued_at="2026-10-29T11:00:00+00:00")
    link = f"@workspace:{world.workspace_id}/chat_s"
    script = [
        ToolCall("session_search", {"query": "pineapple"}),
        ToolCall("session_search", {"session_id": link}, parallel=[
            ("session_search", {"session_id": f"@workspace:{other}/other_session"}),
        ]),
        Text("Finished searching."),
    ]
    with FakeLLMServer(script) as provider:
        write_hermes_home(get_hermes_home(), provider.base_url, extra_config=OFFLINE_CONFIG + NO_BACKGROUND_REVIEW)
        # A real operator turn starts the process-wide gateway and its worker pools.
        # Run it in its own process, inheriting this test's isolated home and runtime root.
        subprocess.run([sys.executable, "-c", textwrap.dedent("""\
            from agent_runtime.vocabulary import AgentPersona
            from agent_runtime.agents.identity.persona_runtime import GPTPersonaRuntime

            persona = AgentPersona(id="dev", role="dev", display_name="Me", provider="custom",
                                   model="fake-model", api_mode="chat_completions", system_prompt_path="")
            turn = GPTPersonaRuntime().mission_chat_reply(
                persona, "Search the older chats.", session_id="cur", turn_id="t-recall",
                persona_instance_id="personainst_me",
            )
            assert turn.final_response == "Finished searching.", turn.final_response
        """)], cwd=REPO, timeout=60, check=True)
        replies = [json.loads(message["content"]) for message in provider.main_requests()[-1]["messages"]
                   if message["role"] == "tool"]
    discovered, shared, outside = replies
    assert outside["success"] is False and other in outside["error"]
    assert "orchard schedule" not in json.dumps(replies)
    if not (recall_enabled and sharing):
        assert [hit["session_id"] for hit in discovered["results"]] == ["own_old"]
        assert shared["success"] is False and "pineapple deploy runbook" not in json.dumps(replies)
        return
    assert [hit["session_id"] for hit in discovered["results"]] == ["own_old", "chat_s"]
    assert discovered["results"][1]["link"] == link
    assert discovered["results"][1]["shared_from"]["author"] == "Alice"
    assert shared["messages"][0]["content"] == "the pineapple deploy runbook"


def test_no_module_but_the_fold_and_recall_opens_the_shared_stores():
    """NEGATIVE source walk: memory extraction and every other reader never name the shared store.

    Positive control: the walk finds the two modules that ARE allowed, so it is reading the tree.
    """
    pattern = re.compile(r"\b(?:workspace_chat_store_(?:path|home)|open_shared_store|shared_store_reader)\b")
    allowed = {"agent_runtime/chats/__init__.py", "agent_runtime/chats/workspace_shared/workspace_chat_fold.py", "agent_runtime/chats/workspace_shared/workspace_chat_recall.py", "agent_runtime/install_roots/paths.py"}
    hits = set()
    for root in ("agent_runtime", "agent", "tools", "hermes_cli", "plugins"):
        for path in (REPO / root).rglob("*.py"):
            if pattern.search(path.read_text(encoding="utf-8", errors="replace")):
                hits.add(path.relative_to(REPO).as_posix())
    assert {"agent_runtime/chats/workspace_shared/workspace_chat_fold.py", "agent_runtime/chats/workspace_shared/workspace_chat_recall.py"} <= hits
    assert hits <= allowed, sorted(hits - allowed)
    assert "agent/background_review.py" not in hits


def test_the_agents_registered_tool_call_recalls_across_the_enabled_stores(world):
    """The seam in tools/session_search_tool.py: the registry's handler, not only the fork's door, merges.

    Positive control: with the switch off the same call answers the own store only.
    """
    import tools.session_search_tool
    from tools.registry import registry

    handler = registry.get_entry("session_search", scope=None).handler

    def call(args):
        with launcher_invocation("operator", "cur", "turn-1", persona_instance_id="personainst_me"):
            return json.loads(handler(args, db=world, current_session_id="cur"))

    assert [r["session_id"] for r in call({"query": "pineapple"})["results"]] == ["own_old"]
    _recall(True)
    found = call({"query": "pineapple"})
    assert {r["session_id"] for r in found["results"]} == {"own_old", "chat_s"}
    assert next(r for r in found["results"] if r["session_id"] == "chat_s")["shared_from"]["author"] == "Alice"
    read = call({"session_id": f"@workspace:{world.workspace_id}/chat_s"})
    assert read["mode"] == "read" and read["messages"][0]["content"] == "the pineapple deploy runbook"
