"""Eternia's chat lists hear when a chat is created, deleted, archived, renamed or auto-titled, the command line
included.

Rows RT-PKG-THE-CHATS-LIST-PUSH-ALSO-FIRES-WHEN-A-CHAT-IS-DELETED-RENAMED-OR-ARCHIVED and
RT-PKG-A-CHAT-MADE-FROM-THE-COMMAND-LINE-REACHES-ETERNIAS-CHAT-LIST-PUSH. A connection subscribes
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
from contextlib import closing

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.serve import RpcContext
from agent_runtime.serve import LISTS_CHANGED_METHOD, release_all
from agent_runtime.vocabulary import CALLER_LOCAL_CONSOLE, RpcCaller
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.chat_seed import agent_with_profile, chat_store, stored_chat
from tests.agent_runtime.placed_agent import (  # noqa: F401  (fixtures)
    OTHER, OWNER, PERSONA, WORKSPACE, placed_agent, qa_persona)
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)
from tests.agent_runtime.test_instance_history import create

pytestmark = pytest.mark.timeout(120)

_OTHER_PROCESS_DELETE = """
from hermes_time import now
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event
EventLog().append(Event(type="persona_chat.deleted", task_id=None, run_id=None, persona_id="qa", ts=now(),
                        payload={"session_id": "persona_chat_from_cli", "deleted_session": True,
                                 "persona_instance_id": "personainst_cli", "client_scope": "a" * 64}))
"""

_OTHER_PROCESS_PLACE = """
import sys
import agent_runtime.rpc_methods
from agent_runtime.serve import serve_rpc
for _again in range(2):
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "p", "method": "runtime.agent.place", "params": {
        "persona_id": "qa", "workspace_id": sys.argv[1], "idempotency_key": "from-cli", "client_scope": "a" * 64}})
print(reply["result"]["default_chat_session_id"])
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

    def moves(self, *, created: bool = False) -> list[tuple[str, str]]:
        return [(notice["session_id"], notice["change"]) for notice in
                (frame["params"] for frame in self.frames if frame["method"] == LISTS_CHANGED_METHOD)
                if notice["kind"] == "chats" and (notice["change"] == "created") is created]

    def wait_for(self, count: int, *, created: bool = False) -> list[tuple[str, str]]:
        wait_for(lambda: len(self.moves(created=created)) >= count, 15, interval=0.05,
                 what=f"{count} chats notice(s)")
        time.sleep(0.6)  # one more poll: nothing extra arrives
        return self.moves(created=created)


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


def test_a_chat_another_process_made_is_heard_as_created(placed_agent):  # noqa: F811
    """A new agent's chat, made by another process, reaches the serve's chats push once, and only its account hears it.

    KILLING MUTATION (seen red): ``ensure_persona_chat_session`` not announcing ``created`` -> unheard."""

    _quiet_follower()
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    try:
        made = subprocess.run([sys.executable, "-c", _OTHER_PROCESS_PLACE, WORKSPACE], env=dict(os.environ),
                              cwd=os.getcwd(), timeout=60, capture_output=True, text=True)
        assert made.returncode == 0, made.stderr[-2000:]
        heard = watcher.wait_for(1, created=True)
        heard_by_stranger = stranger.moves(created=True)
    finally:
        release_all("w")
        release_all("s")

    assert heard == [(made.stdout.strip().splitlines()[-1], "created")]
    assert heard_by_stranger == []


def _hermes_sessions(*argv: str) -> None:
    done = subprocess.run([sys.executable, "-m", "hermes_cli.main", "sessions", *argv], env=dict(os.environ),
                          cwd=os.getcwd(), timeout=120, capture_output=True, text=True)
    assert done.returncode == 0, (done.stdout, done.stderr)


def _quiet_follower() -> None:
    """An earlier test's follower stops at its next poll; one still running keeps that test's log offset."""

    from agent_runtime.serve.socket import list_changes

    wait_for(lambda: list_changes._follower is None, 5, interval=0.05, what="the earlier follower stopping")


def test_a_chat_renamed_from_the_command_line_is_heard_as_renamed(placed_agent):  # noqa: F811
    """``hermes sessions rename`` on an agent's chat reaches the chats push once, and only its account hears it.

    KILLING MUTATION (seen red): ``chat_list_moves.announce_stored_chat_renamed`` returning without announcing ->
    unheard."""

    chat = create(placed_agent, "cli-renamed")
    _quiet_follower()
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    try:
        _hermes_sessions("rename", chat, "Release", "review")
        heard = watcher.wait_for(1)
        heard_by_stranger = stranger.moves()
    finally:
        release_all("w")
        release_all("s")

    assert heard == [(chat, "renamed")]
    assert heard_by_stranger == []


def test_a_chat_deleted_from_the_command_line_is_heard_as_deleted(placed_agent):  # noqa: F811
    """``hermes sessions delete`` on an agent's chat reaches the chats push once, and only its account hears it.

    KILLING MUTATION (seen red): ``chat_list_moves.stored_chat_delete_notice``'s call returning without
    announcing -> unheard."""

    chat = create(placed_agent, "cli-deleted")
    _quiet_follower()
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    try:
        _hermes_sessions("delete", chat, "--yes")
        heard = watcher.wait_for(1)
        heard_by_stranger = stranger.moves()
    finally:
        release_all("w")
        release_all("s")

    assert heard == [(chat, "deleted")]
    assert heard_by_stranger == []


def _row(chat: str) -> dict:
    """The chat's row on ``runtime.operator.conversation.list`` (Eternia's AI Chat history)."""

    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    install = ensure_install_identity(roots.store_root()).install_id
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "dir", "method": "runtime.operator.conversation.list",
                                      "params": {"install_id": install, "client_scope": OWNER}},
                                     RpcContext(caller=LOCAL_CONSOLE))
    return next(row for row in reply["result"]["conversations"] if row["session_id"] == chat)


def _turn_with_a_question(owner, chat: str, home=None) -> tuple[list[tuple[str, str]], list[tuple[str, str]], list[tuple]]:
    """A turn of the chat asks, is answered and ends: what its account heard, what another heard, and the chat's
    ``(runtime_state, clarify_token)`` while it ran, asked, went on and was over."""

    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    seen = []

    def look() -> None:
        row = _row(chat)
        seen.append((row["runtime_state"], row["clarify_token"]))

    try:
        owner.start(chat, home)
        look()
        token = owner.ask(chat, "Ship it?")
        look()
        running = owner._running[chat]
        owner.waiting.pop(chat)
        running["unit"]["waiting_for_user"] = False
        owner._tell(running["home"], "persona_chat.question_settled", chat, None, question_id=token)
        look()
        owner.end(chat)
        look()
        heard = watcher.wait_for(4)
        return heard, stranger.moves(), [(state, asked and asked == token) for state, asked in seen]
    finally:
        release_all("w")
        release_all("s")


_HEARD = ["turn_started", "asked", "answered", "turn_ended"]


def test_a_running_turn_reads_busy_and_only_its_account_hears_it(placed_agent, recorded_owner):  # noqa: F811
    """Row RT-PKG-THE-CHAT-LIST-SAYS-WHICH-CHATS-ARE-RUNNING-OR-WAITING-ON-A-QUESTION-AND-TELLS-WHEN-THAT-CHANGES.
    KILLING MUTATIONS (each seen red): ``LiveChats.mark_running`` doing nothing -> not busy mid-turn;
    ``OwnerActivity.settle`` telling nothing -> no ``turn_ended``; ``list_changes._chat_activity`` publishing with no
    owner -> the other account hears it."""

    chat = create(placed_agent, "running")
    _quiet_follower()

    heard, heard_by_stranger, seen = _turn_with_a_question(recorded_owner, chat)

    assert seen[:3] == [("busy", None), ("busy", True), ("busy", None)]
    assert seen[3][0] != "busy" and seen[3][1] is None
    assert heard == [(chat, change) for change in _HEARD]
    assert heard_by_stranger == []


def test_a_chats_permission_change_tells_its_owner_and_moves_its_row(placed_agent):  # noqa: F811
    """Row RT-FU-AN-AGENTS-MODEL-SKILLS-OR-A-CHATS-PERMISSION-CHANGE-TELLS-THE-LISTS: ``runtime.persona.permission.set``
    says one ``permission_changed`` chats notice to the chat's owner (the other account hears nothing), and the
    chat's ``runtime.operator.conversation.list`` row carries the new mode. KILLING MUTATIONS (each seen red):
    ``ChatToolPermissionStore.set`` not telling -> nothing heard; the row's ``permission_mode`` stamped None."""

    from agent_runtime.serve import RpcContext as _Context
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    chat = create(placed_agent, "guarded")

    def mode() -> str:
        from agent_runtime.install_roots import ensure_install_identity
        from agent_runtime.install_roots import roots

        install = ensure_install_identity(roots.store_root()).install_id
        reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "dir", "method": "runtime.operator.conversation.list",
                                          "params": {"install_id": install, "client_scope": OWNER}},
                                         _Context(caller=LOCAL_CONSOLE))
        return next(row for row in reply["result"]["conversations"] if row["session_id"] == chat)["permission_mode"]

    before = mode()
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    try:
        reply = serve_rpc.handle_request(
            {"jsonrpc": "2.0", "id": "p", "method": "runtime.persona.permission.set",
             "params": {"persona_id": PERSONA, "session_id": chat, "mode": "read_only", "reason": "review"}},
            _Context(caller=LOCAL_CONSOLE))
        assert reply.get("result", {}).get("ok"), reply
        heard, heard_by_stranger = watcher.wait_for(1), stranger.moves()
    finally:
        release_all("w")
        release_all("s")

    assert before != "read_only" and mode() == "read_only"
    assert heard == [(chat, "permission_changed")]
    assert heard_by_stranger == []


def test_an_agents_own_store_chat_tells_its_owner(tmp_path, monkeypatch, isolate_agent_runtime_root, recorded_owner):  # noqa: F811
    """Row RT-FU-A-PLACED-AGENTS-CHAT-TELLS-THE-CHAT-LISTS-WHEN-IT-STARTS-OR-ENDS-A-TURN-OR-ASKS: a chat in its agent's
    own profile store, not the serve's, tells its owner all the same; the other account hears nothing.
    KILLING MUTATION (seen red): ``chat_list_moves.listed_chat_owner`` opening the process store -> nothing heard."""

    from hermes_constants import get_hermes_home

    monkeypatch.setenv("HERMES_HEAD_HOME", str(get_hermes_home()))
    home, agent = agent_with_profile("neko")
    with closing(chat_store(home)) as db:
        chat = stored_chat(db, f"persona_chat_{agent.id}_0123456789ab", "neko", client_scope=OWNER)
    with closing(chat_store()) as db:
        assert db.sessions.get(chat) is None
    _quiet_follower()

    heard, heard_by_stranger, _seen = _turn_with_a_question(recorded_owner, chat, home)

    assert heard == [(chat, change) for change in _HEARD]
    assert heard_by_stranger == []
