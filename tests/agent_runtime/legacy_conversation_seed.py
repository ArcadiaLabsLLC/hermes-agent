"""What a retired profile-scoped conversation left on disk, written as its turn path wrote it.

The path that wrote these rows is gone (RT-ONE-TURN-ENGINE-FOR-OPERATOR-CHAT-AND-INTELLIGENCE-CHAT), so
the tests that read them seed the same bytes: a route with its turn receipts in
``native_conversation_routes.db``. The writer mirrors the retired one's SQL.
"""
from __future__ import annotations

import os
from pathlib import Path

from hermes_cli.sqlite_util import transaction

from agent_runtime.chats import ConversationScope, TurnState
from agent_runtime.vocabulary import canonical_json_sha256


def seed_turn(store, route, turn_id: str, state: TurnState = TurnState.COMPLETED, payload=None) -> None:
    """One turn receipt, as the retired ``ConversationStore.admit`` + ``settle`` left it."""
    with transaction(store.connect(), immediate=True) as db:
        db.execute("INSERT INTO conversation_turns (conversation_id,turn_id,digest,state,execution_id) "
                   "VALUES(?,?,?,?,?)", (route.id, turn_id, canonical_json_sha256(payload or {"text": turn_id}), state,
                                         "native-turn-" + canonical_json_sha256([route.id, turn_id])))


def seed_route(store, scope: ConversationScope, key: str, cwd: str, home: Path, *, native_id: str = "",
               turns=(), worker=(os.getpid(), 1.0)):
    """A route as the retired service left it: reserved, bound to its stored native session, its turns settled.
    ``worker`` is the process that ran them; the default names one that is gone (this pid, another start time)."""
    route, _ = store.reserve(scope, key, cwd, str(Path(home).resolve()))
    with transaction(store.connect(), immediate=True) as db:
        db.execute("UPDATE conversation_routes SET native_id=?,worker_pid=?,worker_created=? WHERE id=?",
                   (native_id, worker[0], worker[1], route.id))
    route = store.get(route.id, scope)
    for turn in turns:
        seed_turn(store, route, *turn) if isinstance(turn, tuple) else seed_turn(store, route, turn)
    return route
