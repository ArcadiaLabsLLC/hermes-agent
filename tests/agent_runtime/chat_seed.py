"""A stored chat of one agent in a home of its own (``fixture``), a question waiting in it (``ask``), and the
operator's conversation verbs (``call``)."""

import json
import os
import uuid
from contextlib import closing

import agent_runtime.rpc_methods  # noqa: F401  (the serve process registers every RPC family at start-up; tests call ``call`` in a fresh interpreter)
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.install_roots import ensure_install_identity, roots
from agent_runtime.serve import serve_rpc
from agent_runtime.vocabulary import PersonaInstance
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from tests._downstream.state_db_scope import open_test_store


def fixture(home, monkeypatch, name, *, persona_id="builder"):
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HERMES_HOME", str(home))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(home))
    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(home / "runtime"))
    install = ensure_install_identity(roots.store_root()).install_id
    instance = f"personainst_{persona_id}"
    session = f"persona_chat_{instance}_123456abcdef"
    store = PersonaInstanceStore()
    store.write(PersonaInstance(id=instance, persona_id=persona_id, role="builder",
        display_name=name, runtime_root=str(roots.store_root()),
        workspace_id="ws", default_chat_session_id=session))
    with closing(open_test_store(db_path=home / "state.db")) as db:
        db.sessions.create(NewSession(session_id=session, source=PERSONA_CHAT_SESSION_SOURCE))
        for i in range(44):
            db.messages.append(
                session, NewMessage(role="user" if i % 2 == 0 else "assistant", content=f"{name} message {i}")
            )
    # The row stands in "ws": nothing decodes a hidden copy global any more
    # (RT-HERMES-STOPS-MAKING-A-HIDDEN-COPY-OF-EVERY-AGENT), so its identity names its workspace.
    return dict(install_id=install, workspace_id="ws", persona_id=persona_id,
        persona_instance_id=instance, session_id=session)


def old_turn(session_id, message_id, *, at="2026-12-01T10:00:00Z", elements=(), **facts):
    """The record a turn of before the session owner left in the chat's journal, as it is on disk: ended, its reply
    recorded. ``facts``: more of its top-level fields."""
    from agent_runtime.chat_turn import storage

    path = storage._session_file_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    held = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    held[message_id] = {"schema_version": 3, "turn_id": message_id, "state": "projected", "started_at": at,
                        "updated_at": at, "ended_at": at, "root_chat_session_id": session_id,
                        "elements": list(elements), **facts}
    path.write_text(json.dumps(held), encoding="utf-8")


def agents_load(monkeypatch, *paths, **frame):
    """The media calls find these files as the ones an agent loads, instead of asking the roster; ``frame``: whose."""
    from agent_runtime import prompt_observability

    rows = [{"path": str(path), "name": path.name, "included": True} for path in paths]
    monkeypatch.setattr(prompt_observability, "live_context_frames",
                        lambda reader, readable: [{"context_files": rows, **frame}])


def old_prompt_row(row, *, at=None):
    """What a turn of before the session owner stored about its prompt: the row's file, its skill lists by their hash,
    and its place, the newest, in its chat's index. ``at``: the file's time."""
    from agent_runtime.prompt_observability import prompt_observability_dir, prompt_observability_index_path
    from agent_runtime.prompt_observability.catalog_store import _store_skills_catalog
    from agent_runtime.prompt_observability.hoist import _skills_list_content_hash

    row = dict(row)
    for field in ("accessible_skills", "available_skills"):
        if (skills := row.pop(field, None)) is not None:
            row[f"{field}_ref"] = _skills_list_content_hash(skills)
            _store_skills_catalog(row[f"{field}_ref"], skills)
    path, index = prompt_observability_dir() / f"{row['context_id']}.json", prompt_observability_index_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(row), encoding="utf-8")
    if at is not None:
        os.utime(path, (at, at))
    held = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {"schema_version": 1, "entries": []}
    lane = {"instance_id": row.get("persona_instance_id", ""), "session_id": row.get("session_id", "")}
    entry = next((each for each in held["entries"] if lane.items() <= each.items()), None)
    if entry is None:
        held["entries"].append(entry := {**lane, "context_ids": []})
    entry.update(persona_id=row.get("persona_id", ""),
                 context_ids=[row["context_id"], *(each for each in entry["context_ids"] if each != row["context_id"])])
    index.write_text(json.dumps(held), encoding="utf-8")


def ask(session_id, question="Which branch?", choices=(), *, instance_id=None, token=None, requested_by=None):
    """The record a turn of before the session owner that asked *question* left, and its ``clarify_token`` (the asking
    turn's ``client_message_id``)."""
    token = token or f"agent-chat-send-{uuid.uuid4().hex[:12]}"
    old_turn(session_id, token, persona_instance_id=instance_id, requested_by=requested_by,
             auxiliary_result={"clarify": {"question": question, "choices": list(choices)}})
    return token


def call(operation, params):
    return serve_rpc.handle_request(dict(jsonrpc="2.0", id="read",
        method=f"runtime.operator.conversation.{operation}", params=params), serve_rpc.RpcContext())


def chat_store(home=None):
    """The store this process reads its agents' chats from, or the one in ``home``, opened to write; closed when the
    test ends."""
    from agent_runtime.chats import chat_session_db_path

    return open_test_store(db_path=chat_session_db_path() if home is None else home / "state.db")


def stored_chat(db, session_id, persona_id, *, title=None, messages=(), **owner):
    """An agent's chat as the store holds it: its agent's name on the row, and ``client_scope``, ``lens_monitor_id`` or
    another owner fact where ``owner`` names one. ``messages`` are ``(role, text)``."""
    from agent_runtime.vocabulary import chat_session_owner_instance_id

    named = {"persona_id": persona_id, "persona_instance_id": chat_session_owner_instance_id(session_id),
             "mission_chat_root_id": session_id, **owner}
    db.sessions.create(NewSession(session_id=session_id, source=PERSONA_CHAT_SESSION_SOURCE,
                                  model_config={key: value for key, value in named.items() if value is not None}))
    if title:
        db.sessions.set_title(session_id, title)
    for role, text in messages:
        db.messages.append(session_id, NewMessage(role=role, content=text))
    return session_id


def agent_with_profile(name, *, placement="1"):
    """``(profile home, agent)``: the agent ``name`` with a profile of its own and one placed copy, as every agent whose
    chats the session owner runs has. ``HERMES_HOME`` is the test's already."""
    from agent_runtime.agents import AgentStore
    from agent_runtime.vocabulary import AgentPersona
    from hermes_cli.profiles import create_profile, get_profile_dir

    create_profile(name, no_alias=True, no_skills=True)
    AgentStore().save(AgentPersona(id=name, display_name=name.title(), role="agent", hermes_profile=name))
    agent = PersonaInstance(id=f"personainst_{name}_{placement}", persona_id=name, role="agent",
                            display_name=name.title(), runtime_root=str(roots.store_root()), workspace_id="ws1")
    PersonaInstanceStore().write(agent)
    return get_profile_dir(name), agent
