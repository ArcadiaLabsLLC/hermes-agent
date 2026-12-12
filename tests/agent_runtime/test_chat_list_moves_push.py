"""Eternia's chat lists hear when a chat is deleted, archived, renamed or auto-titled, the command line included.

Row RT-PKG-THE-CHATS-LIST-PUSH-ALSO-FIRES-WHEN-A-CHAT-IS-DELETED-RENAMED-OR-ARCHIVED. A connection subscribes
with ``runtime.lists.subscribe``; the verbs run through the RPC (``runtime.persona.chat.archive`` /
``.unarchive`` / ``.rename`` / ``.delete``, the delete being the command line's own ``chat_delete``), and a
delete announced by ANOTHER process reaches it too: each says one ``runtime.lists.changed {kind: chats,
change}``, read off the event log, and only to connections whose account may read the chat.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from agent_runtime import serve_rpc
from agent_runtime.serve_rpc.protocol import RpcContext
from agent_runtime.serve_workspace_subscriptions import LISTS_CHANGED_METHOD, release_all
from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, RpcCaller
from tests.agent_runtime.test_instance_history import OTHER, OWNER, create
from tests.agent_runtime.test_serve_rpc_open_chat import PERSONA, placed_agent, qa_persona  # noqa: F401

pytestmark = pytest.mark.timeout(120)

_OTHER_PROCESS_DELETE = """
from hermes_time import now
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event
EventLog().append(Event(type="persona_chat.deleted", task_id=None, run_id=None, persona_id="qa", ts=now(),
                        payload={"session_id": "persona_chat_from_cli", "deleted_session": True,
                                 "persona_instance_id": "personainst_cli", "client_scope": "a" * 64}))
"""


class _Watcher:
    def __init__(self, key: str, client_scope: str | None) -> None:
        self.frames: list[dict] = []
        self.context = RpcContext(connection_key=key, transport="socket", emit=self.frames.append,
                                  caller=RpcCaller(kind=CALLER_LOCAL_CONSOLE, connection_key=key,
                                                   transport="socket"))
        params = {"client_scope": client_scope} if client_scope else {}
        assert self._call("runtime.lists.subscribe", params)["result"] == {"subscribed": True}

    def _call(self, method: str, params: dict) -> dict:
        return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                                        self.context)

    def moves(self) -> list[tuple[str, str]]:
        return [(notice["session_id"], notice["change"]) for notice in
                (frame["params"] for frame in self.frames if frame["method"] == LISTS_CHANGED_METHOD)
                if notice["kind"] == "chats" and notice["change"] != "created"]

    def wait_for(self, count: int) -> list[tuple[str, str]]:
        deadline = time.monotonic() + 15
        while len(self.moves()) < count and time.monotonic() < deadline:
            time.sleep(0.05)
        time.sleep(0.6)  # one more poll: nothing extra arrives
        return self.moves()


def _verb(method: str, params: dict) -> dict:
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": "v", "method": method, "params": params})


def test_a_chats_delete_archive_and_rename_each_push_one_notice(placed_agent):  # noqa: F811
    """KILLING MUTATIONS (each seen red): the follower not publishing (``serve.list_changes._follow``) -> nothing
    heard; ``chat_verbs.archive`` not announcing its move -> the archive and unarchive go unheard."""

    instance = placed_agent["persona_instance_id"]
    saved = create(placed_agent, "saved")
    doomed = create(placed_agent, "doomed")
    create(placed_agent, "loaded")
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    try:
        assert _verb("runtime.persona.chat.archive", {"session_id": saved, "client_scope": OWNER})["result"]["ok"]
        assert _verb("runtime.persona.chat.unarchive", {"session_id": saved, "client_scope": OWNER})["result"]["ok"]
        renamed = _verb("runtime.persona.chat.rename", {
            "session_id": saved, "persona_id": PERSONA, "persona_instance_id": instance,
            "client_scope": OWNER, "title": "Release review"})
        assert renamed["result"]["title"] == "Release review", renamed
        deleted = _verb("runtime.persona.chat.delete", {"session_id": doomed, "persona_instance_id": instance,
                                                        "client_scope": OWNER})
        assert deleted["result"]["deleted_session"] is True, deleted
        subprocess.run([sys.executable, "-c", _OTHER_PROCESS_DELETE], check=True, env=dict(os.environ),
                       cwd=os.getcwd(), timeout=60)
        heard = watcher.wait_for(5)
        heard_by_stranger = stranger.moves()
    finally:
        release_all("w")
        release_all("s")

    assert heard == [(saved, "archived"), (saved, "unarchived"), (saved, "renamed"), (doomed, "deleted"),
                     ("persona_chat_from_cli", "deleted")]
    assert heard_by_stranger == []
