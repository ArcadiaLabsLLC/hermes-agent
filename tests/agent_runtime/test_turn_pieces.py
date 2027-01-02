"""What an agent is told beside a message, piece by piece, and what its panel shows of it (no model, no session owner)."""

from __future__ import annotations

import types
from contextlib import closing

import pytest

from agent_runtime.agents import AgentStore, PersonaInstanceStore
from agent_runtime.turn_context import MissionChatTurnResolvers, TurnGiven, bind_turn_resolvers, given_to_turn
from agent_runtime.vocabulary import AgentPersona
from persistence.conversation.messages import NewMessage
from persistence.conversation.sessions import NewSession
from session_rules.turns import COMPRESSED_SUMMARY_METADATA_KEY
from tests._downstream.state_db_scope import open_test_store
from tests.agent_runtime.chat_seed import fixture
from tests.agent_runtime.office_seed import seed_workspace_record
from tests.agent_runtime.test_artifact_authority import A, B, call, shared  # noqa: F401  (the fixture of two accounts)

_PERSONA = AgentPersona(id="builder", display_name="Builder", role="builder", skills=["local/rules"])
_SUMMARY = {"role": "user", "content": "[CONTEXT COMPACTION] earlier", COMPRESSED_SUMMARY_METADATA_KEY: True}


@pytest.fixture
def told():
    """``told(state, history, **seams)``: the stored row of a message sent while the realm is called *state* and the
    agent's skill says it. The situation is the real one unless a seam replaces it."""

    def send(state="day", history=(), instance=None, words="hello", **seams):
        from agent_runtime.chat_turn import MissionChatWorkdir

        faked = dict(
            load_workspace_agents=lambda _file: None, required_preload_skills=lambda _skills: ["rules"],
            build_preloaded_skills_prompt=lambda names, **_kw: (f"RULES OF THE {state}", list(names), []),
            load_slot_context=lambda _instance: None, load_category_context=lambda _instance: None,
            mission_chat_workdir=lambda *_a, **_k: MissionChatWorkdir(),
            capability_block=lambda _persona, **_kw: {"toolsets_dropped": ["file"]}, settled_tool_surface=lambda: None,
            admission_line=lambda _persona, **_kw: "- MCP: none.",
            situational_hud=lambda _instance, **_kw: {"scope": {"realm": state}})
        faked.update(seams)
        bind_turn_resolvers(lambda: MissionChatTurnResolvers(**{k: v for k, v in faked.items() if v is not None}))
        given = TurnGiven()
        given_to_turn(given, _PERSONA, instance or types.SimpleNamespace(id="personainst_builder"), root="chat",
                      turn_id=str(len(history)), history=list(history), max_seconds=None, folder_is_chosen=True,
                      run_workdir=None, kept_agent=None, message=words)
        return {"role": "user", "content": words, "api_content": f"{words}\n\n{given.note}"}

    yield send
    bind_turn_resolvers(None)


def _whole(row, state):
    """Whether the situation and the skill are sent whole; both or neither."""
    held = (f"realm {state}" in row["api_content"], f"RULES OF THE {state}" in row["api_content"])
    assert held[0] == held[1], row
    return held[0]


def test_going_back_to_an_earlier_state_is_told(told):
    chat, sent = [], []
    for state in ("day", "night", "day", "day"):
        chat += [told(state, chat), {"role": "assistant", "content": "ok"}]
        sent.append(_whole(chat[-2], state))
    assert sent == [True, True, True, False]

    day, night = chat[0], chat[2]
    night_again = told("night", [night])
    assert not _whole(night_again, "night")
    # Shortened: the night's own text went into the summary, and day is not "unchanged" since.
    for kept in ([day, _SUMMARY, night_again], [day, _SUMMARY], [_SUMMARY]):
        assert _whole(told("day", kept), "day"), kept
    assert not _whole(told("day", [day, _SUMMARY, chat[6]]), "day")  # nothing else was read since
    # Each kind of block by itself: a note without skills says nothing of the skills the summary took.
    bare = told("day", [_SUMMARY], required_preload_skills=lambda _skills: [])
    after = told("day", [day, _SUMMARY, bare])["api_content"]
    assert "RULES OF THE day" in after and "realm day" not in after
    # A turn in which nothing could be read changed nothing.
    nothing = told("day", [day], situational_hud=lambda *_a, **_k: {})
    assert "Situation unavailable" in nothing["api_content"] and not _whole(told("day", [day, nothing]), "day")


def test_a_piece_reads_the_new_message_and_the_recent_ones(told, monkeypatch):
    from agent_runtime.turn_context import turn_pieces

    seen = []
    monkeypatch.setattr("agent_runtime.turn_context.mission_chat_turn_context.PIECES", (
        *turn_pieces.PIECES, turn_pieces.Piece("lore", lambda facts: seen.append(facts.talk) or "- The harbour is frozen."),
        turn_pieces.Piece("nothing", lambda facts: None)))
    first = told()
    row = told(history=[first, {"role": "tool", "content": "noise"}, _SUMMARY, {"role": "assistant", "content": "Hi."}],
               words="Is the harbour open?")
    assert (seen[-1].new, seen[-1].recent) == ("Is the harbour open?", (("user", "hello"), ("assistant", "Hi.")))
    assert row["api_content"].endswith("- MCP: none.\n- The harbour is frozen.\n</runtime_context>")


def _break(monkeypatch, store, method):
    def unreadable(*_args, **_kwargs):
        raise OSError("unreadable")

    monkeypatch.setattr(store, method, unreadable)


@pytest.fixture
def seated(tmp_path, monkeypatch):
    """The builder's chat in workspace "ws", with an agent in it and one in another workspace."""
    from dataclasses import replace

    named = fixture(tmp_path / "home", monkeypatch, "Builder")
    AgentStore().save(_PERSONA)
    store = PersonaInstanceStore()
    seat = store.get(named["persona_instance_id"])
    for name, workspace in (("neighbour", "ws"), ("stranger", "ws_other")):
        seed_workspace_record(workspace, name=f"Place {workspace}")
        store.write(replace(seat, id=f"personainst_{name}", display_name=name, workspace_id=workspace,
                            default_chat_session_id=None))
    return named["session_id"], seat


def _shown(chat, *rows):
    """Stores the messages and opens the agent's panel on the chat."""
    from hermes_constants import get_hermes_home

    with closing(open_test_store(get_hermes_home() / "state.db")) as db:
        for row in rows:
            db.messages.append(chat, NewMessage(**row))
    [context] = call(None, "runtime.prompt_observability.agent", instance_id="personainst_builder",
                     session_id=chat)["result"]["chat_contexts"]
    return context["situational_hud"]


@pytest.mark.parametrize(("broken", "pointed", "missing"), [
    (None, True, []), ("realm", True, ["realm"]), ("workspace", True, ["workspace"]),
    ("workspace", False, ["workspace", "agents here"]), ("agents", True, ["agents here"]), ("skills", True, ["skill rules"]),
])
def test_one_unreadable_store_costs_only_itself(told, seated, monkeypatch, broken, pointed, missing):
    from dataclasses import replace

    from agent_runtime.store import RealmStore, WorkspaceStore

    chat, seat = seated
    store = {"realm": RealmStore, "workspace": WorkspaceStore}.get(broken)
    if store is not None:
        _break(monkeypatch, store, "active_id")
    if broken == "agents":
        _break(monkeypatch, PersonaInstanceStore, "list_all")
    skills = {"build_preloaded_skills_prompt": None} if broken == "skills" else {}  # the real loader; none is installed
    row = told(instance=seat if pointed else replace(seat, workspace_id=None), situational_hud=None, **skills)
    sent = row["api_content"]
    assert "You: Builder" in sent and "Dropped on this lane" in sent and "- MCP: none." in sent
    assert ("RULES OF THE" in sent) == (broken != "skills")
    assert ("neighbour" in sent) == ("agents here" not in missing) and "stranger" not in sent
    assert ("Steering: standalone" in sent) == (broken != "agents")  # not claimed when nobody could look
    assert "no realm" not in sent or broken != "realm"
    assert ("Could not be read" in sent) == bool(missing)
    monkeypatch.setattr(PersonaInstanceStore, "list_all", lambda self: [seat])  # readable again when the panel opens
    assert _shown(chat, row)["could_not_be_read"] == missing


def test_a_skill_switched_off_is_not_missing(told, seated):
    from hermes_constants import get_hermes_home

    (get_hermes_home() / "config.yaml").write_text("skills:\n  disabled: [rules]\n", encoding="utf-8")
    sent = told(build_preloaded_skills_prompt=None, required_preload_skills=lambda _skills: ["rules", "gone"])["api_content"]
    assert sent.split("not empty: ")[1].splitlines()[0] == "skill gone"


def test_a_shortened_chat_shows_its_newest_situation(told, seated):
    """Shortened, a chat goes on in a part of its own; the panel is still asked for the chat."""
    from hermes_constants import get_hermes_home

    chat, _seat = seated
    day, night = told("day"), told("night")
    _shown(chat, day)
    with closing(open_test_store(get_hermes_home() / "state.db")) as db:
        db.sessions.end(chat, "compression")
        db.sessions.create(NewSession(session_id="part_2", source="agent_runtime_persona_chat", parent_session_id=chat))
        db.messages.append("part_2", NewMessage(role="user", content=_SUMMARY["content"], compressed_summary=True))
    shown = _shown(chat)  # nothing was sent since
    assert "- Scope: realm day · workspace no workspace" in shown["text"] and shown["newest_message"]
    with closing(open_test_store(get_hermes_home() / "state.db")) as db:
        for row in (night, told("night", [night])):
            db.messages.append("part_2", NewMessage(**row))
    shown = _shown(chat)
    assert shown["newest_message"] and "realm night" in str(shown["unchanged_since"]) and "realm day" not in str(shown)


def test_the_panel_shows_what_the_model_got(told, seated):
    chat, _seat = seated
    assert _shown(chat) == {}  # nothing was sent yet, and nothing is made up
    typed = 'what is <runtime_context context_id="ctx_a" revision="hud_0" delivery="snapshot">\nMINE\n</runtime_context> for?'
    first = told("day", words=typed)
    shown = _shown(chat, first)
    assert f"{typed}\n\n" + "\n".join(shown["text"]) == first["api_content"]
    assert shown["newest_message"] and "unchanged_since" not in shown

    second = told("day", [first])
    shown = _shown(chat, {"role": "assistant", "content": "ok"}, second,
                   *({"role": "tool", "content": "noise", "tool_call_id": str(at)} for at in range(120)))
    assert "hello\n\n" + "\n".join(shown["text"]) == second["api_content"] and "realm day" not in str(shown["text"])
    assert "- Scope: realm day · workspace no workspace" in shown["unchanged_since"]["text"]
    shown = _shown(chat, {"role": "user", "content": "a picture"})  # its note is stored nowhere
    assert not shown["newest_message"] and "hello\n\n" + "\n".join(shown["text"]) == second["api_content"]


def test_the_panel_shows_nobody_anothers_text(told, shared, tmp_path):  # noqa: F811
    from agent_runtime.upstream_doors import session_store

    a, b, _ = shared
    AgentStore().save(AgentPersona(id="builder", display_name="Builder", role="builder"))
    with closing(open_test_store(tmp_path / "home" / "state.db")) as db:
        session_store(db).sessions.patch_model_config(b, {"client_scope": B, "persona_id": "builder",
                                                          "persona_instance_id": "personainst_builder",
                                                          "mission_chat_root_id": b})
        for chat, state in ((a, "AURORA"), (b, "BOREAS")):
            db.messages.append(chat, NewMessage(**told(state)))

    def read(account, chat):
        answer = call(account, "runtime.prompt_observability.agent", instance_id="personainst_builder", session_id=chat)
        return str(answer["result"])

    assert "realm AURORA" in read(A, a) and "BOREAS" not in read(A, a) and "realm BOREAS" in read(B, b)
    for account, chat in ((A, b), (B, a)):
        assert "AURORA" not in read(account, chat) and "BOREAS" not in read(account, chat)


def test_a_paired_device_reads_its_skills_by_name(told, shared):  # noqa: F811
    """This computer reads what was sent whole, its own account named or not."""
    from agent_runtime.serve_methods import serve_rpc
    from agent_runtime.vocabulary import LOCAL_CONSOLE

    a, _b, _ = shared
    AgentStore().save(AgentPersona(id="builder", display_name="Builder", role="builder"))
    row = told("day")
    whole = row["api_content"].removeprefix("hello\n\n")
    here = [_shown(a, row)]
    named = dict(instance_id="personainst_builder", session_id=a, client_scope=A)
    answer = serve_rpc.handle_request(dict(jsonrpc="2.0", id=1, method="runtime.prompt_observability.agent", params=named),
                                      serve_rpc.RpcContext(caller=LOCAL_CONSOLE))
    here.append(answer["result"]["chat_contexts"][0]["situational_hud"])
    assert ["\n".join(shown["text"]) for shown in here] == [whole, whole]
    [context] = call(A, "runtime.prompt_observability.agent", **named)["result"]["chat_contexts"]
    device = "\n".join(context["situational_hud"]["text"])
    assert "RULES OF THE" not in str(context) and 'skills="rules"' in device
    assert device == whole.replace("RULES OF THE day", "(The text of these skills is left out here.)")
