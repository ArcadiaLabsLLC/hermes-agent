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

import pytest

from agent_runtime.serve import serve_rpc
from agent_runtime.serve import RpcContext
from agent_runtime.serve import LISTS_CHANGED_METHOD, release_all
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

_OTHER_PROCESS_MINT = """
import sys
from agent_runtime.agents import persona_chat_session_id_for
from agent_runtime.chats import ensure_persona_chat_session
from pathlib import Path
from persistence_assembly import open_persistence, profile_scope
db = open_persistence(profile_scope(home=Path(sys.argv[1]).parent), eager=True)
session_id = persona_chat_session_id_for("personainst_cli_1")
assert ensure_persona_chat_session(session_db=db, session_id=session_id, persona_id="qa", required=True,
                                   client_scope="a" * 64)
assert ensure_persona_chat_session(session_db=db, session_id=session_id, persona_id="qa", required=True,
                                   client_scope="a" * 64)
db.close()
print(session_id)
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
        deadline = time.monotonic() + 15
        while len(self.moves(created=created)) < count and time.monotonic() < deadline:
            time.sleep(0.05)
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


def test_a_chat_made_from_the_command_line_is_heard_as_created(isolate_agent_runtime_root, tmp_path):
    """Another process's mint reaches the serve's chats push once, and only its account hears it.

    KILLING MUTATION (seen red): ``ensure_persona_chat_session`` not announcing ``created`` -> unheard."""

    from agent_runtime.serve.socket import list_changes

    # An earlier test's follower stops at its next poll; one still running keeps that test's log offset.
    deadline = time.monotonic() + 5
    while list_changes._follower is not None and time.monotonic() < deadline:
        time.sleep(0.05)
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    try:
        minted = subprocess.run([sys.executable, "-c", _OTHER_PROCESS_MINT, str(tmp_path / "state.db")],
                                check=True, env=dict(os.environ), cwd=os.getcwd(), timeout=60,
                                capture_output=True, text=True).stdout.strip().splitlines()[-1]
        heard = watcher.wait_for(1, created=True)
        heard_by_stranger = stranger.moves(created=True)
    finally:
        release_all("w")
        release_all("s")

    assert heard == [(minted, "created")]
    assert heard_by_stranger == []


def _hermes_sessions(*argv: str) -> None:
    done = subprocess.run([sys.executable, "-m", "hermes_cli.main", "sessions", *argv], env=dict(os.environ),
                          cwd=os.getcwd(), timeout=120, capture_output=True, text=True)
    assert done.returncode == 0, (done.stdout, done.stderr)


def _quiet_follower() -> None:
    """An earlier test's follower stops at its next poll; one still running keeps that test's log offset."""

    from agent_runtime.serve.socket import list_changes

    deadline = time.monotonic() + 5
    while list_changes._follower is not None and time.monotonic() < deadline:
        time.sleep(0.05)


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


def _directory_runtime_state(chat: str) -> str:
    """The chat's word on ``runtime.operator.conversation.list`` (Eternia's AI Chat history)."""

    from agent_runtime.devices.gateway_identity import ensure_install_identity
    from agent_runtime.install_roots import paths
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    install = ensure_install_identity(paths.store_root()).install_id
    reply = serve_rpc.handle_request({"jsonrpc": "2.0", "id": "dir", "method": "runtime.operator.conversation.list",
                                      "params": {"install_id": install, "all_accounts": True}},
                                     RpcContext(caller=LOCAL_CONSOLE))
    return next(row for row in reply["result"]["conversations"] if row["session_id"] == chat)["runtime_state"]


@pytest.mark.parametrize("resident_chats", [False, True], ids=["hot-sessions-off", "hot-sessions-on"])
def test_a_running_turn_reads_busy_on_both_chat_lists(placed_agent, resident_chats):  # noqa: F811
    """Rows RT-FU-THE-CHAT-LISTS-SAY-A-CHAT-IS-RUNNING-WITH-HOT-SESSIONS-OFF and
    RT-PKG-THE-CHAT-LIST-SAYS-WHICH-CHATS-ARE-RUNNING-OR-WAITING-ON-A-QUESTION-AND-TELLS-WHEN-THAT-CHANGES. The serve
    sets up its registry slot as its boot does (resident chats off by default); a turn's own presence starts and
    ends it. KILLING MUTATIONS (each seen red): the presence not calling ``chat_turn_ended`` -> busy after the
    turn; the presence not calling ``chat_turn_started`` -> cold mid-turn and no notices; no busy overlay in
    ``ServeChatRuntimeObserver.observation`` -> cold mid-turn; ``chat_turn_ended`` not telling -> no
    ``turn_ended``."""

    from agent_runtime.chat_turn.engine.chat_turn_presence import ChatTurnPresence
    from agent_runtime.chats import (PersonaChatClarifyTicketStore, initialize_persona_chat_runtime_registry,
                                     reset_persona_chat_runtime_registry)

    instance = placed_agent["persona_instance_id"]
    chat = create(placed_agent, "running")

    def row() -> dict:
        rows = _verb("runtime.persona.chat.list", {"persona_instance_id": instance, "client_scope": OWNER})
        return next(item for item in rows["result"]["chats"] if item["session_id"] == chat)

    initialize_persona_chat_runtime_registry(enabled=resident_chats)
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    tickets, turn = PersonaChatClarifyTicketStore(), ChatTurnPresence()
    try:
        turn.publish_started(session_id=chat, client_message_id="m1", turn_id="t1", persona_id=PERSONA,
                             persona_instance_id=instance)
        running = (row()["runtime_state"], _directory_runtime_state(chat))
        turn.publish_ended()
        idle = (row()["runtime_state"], _directory_runtime_state(chat))
        token = tickets.mint(chat_session_id=chat, persona_instance_id=instance, question="Ship it?")
        waiting = row()["clarify_token"]
        assert tickets.dismiss(token, chat_session_id=chat)[0] == "dismissed"
        heard, heard_by_stranger = watcher.wait_for(4), stranger.moves()
    finally:
        release_all("w")
        release_all("s")
        reset_persona_chat_runtime_registry()

    assert running == ("busy", "busy")
    assert idle == ("cold", "cold")
    assert waiting == token and row()["clarify_token"] is None
    assert heard == [(chat, "turn_started"), (chat, "turn_ended"), (chat, "asked"), (chat, "answered")]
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
        from agent_runtime.devices.gateway_identity import ensure_install_identity
        from agent_runtime.install_roots import paths

        install = ensure_install_identity(paths.store_root()).install_id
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


def test_a_placed_agents_own_store_chat_tells_its_owner(placed_agent, tmp_path, monkeypatch):  # noqa: F811
    """Row RT-FU-A-PLACED-AGENTS-CHAT-TELLS-THE-CHAT-LISTS-WHEN-IT-STARTS-OR-ENDS-A-TURN-OR-ASKS: a placed agent whose
    chats live in its own profile store (``profiles/agent-<id>/state.db``, not the serve's ``profiles/base``) tells
    its owner a held turn's start and end and a question asked and answered; the other account hears nothing.
    KILLING MUTATION (seen red): ``chat_list_moves.listed_chat_owner`` opening the process store -> nothing heard."""

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_turn.engine.chat_turn_presence import ChatTurnPresence
    from agent_runtime.chats import PersonaChatClarifyTicketStore
    from agent_runtime.vocabulary import CHAT_HEAD_KIND_PER_PROFILE

    base, own = tmp_path / "profiles" / "base", tmp_path / "profiles" / "agent-a"
    for home in (base, own):
        home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HERMES_HEAD_HOME", str(base))
    instance = placed_agent["persona_instance_id"]
    store = PersonaInstanceStore()
    record = store.get(instance)
    record.chat_head_home, record.chat_head_kind = str(own), CHAT_HEAD_KIND_PER_PROFILE
    store.update(record)
    chat = create(placed_agent, "own-store")
    assert (own / "state.db").is_file() and not (base / "state.db").is_file()

    _quiet_follower()
    watcher, stranger = _Watcher("w", OWNER), _Watcher("s", OTHER)
    tickets, turn = PersonaChatClarifyTicketStore(), ChatTurnPresence()
    try:
        turn.publish_started(session_id=chat, client_message_id="m1", turn_id="t1", persona_id=PERSONA,
                             persona_instance_id=instance)
        turn.publish_ended()
        token = tickets.mint(chat_session_id=chat, persona_instance_id=instance, question="Ship it?")
        assert tickets.dismiss(token, chat_session_id=chat)[0] == "dismissed"
        heard, heard_by_stranger = watcher.wait_for(4), stranger.moves()
    finally:
        release_all("w")
        release_all("s")

    assert heard == [(chat, "turn_started"), (chat, "turn_ended"), (chat, "asked"), (chat, "answered")]
    assert heard_by_stranger == []
