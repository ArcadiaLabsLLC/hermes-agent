"""What an agent is given on upstream's session authority beside the message: the instructions, folder and environment
of its repo slots, its skills and its Runtime Situation, and none of it in the person's words (real authority turns)."""

from __future__ import annotations

import base64
import json
import uuid
from dataclasses import replace

import pytest

from tests._downstream.load_wait import wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_authority_turn_account import ACCOUNT, _phone, _stamped
from tests.agent_runtime.test_authority_turn_requester import _PEER, _mutate, _owner, _resumed

pytestmark = pytest.mark.timeout(90)  # a real gateway start
_with_tools = pytest.mark.parametrize("persona_turns", ["toolsets: [file, terminal]\n"], indirect=True)
SITUATION = "## Runtime Situation"


@pytest.fixture
def workspace(tmp_path, persona_turns):  # noqa: F811
    from tests.agent_runtime.test_mission_chat_turn_context import _slot_workspace

    return _slot_workspace(tmp_path, {"backend": {"AGENTS.md": "ALWAYS SAY ZEBRA."}, "other": {"AGENTS.md": "SAY OKAPI."}})


def _seat(persona, workspace_id, **fields):
    """The agent copy the chats are for, placed in the workspace."""
    from agent_runtime.agents import PersonaInstanceStore
    from tests.agent_runtime.persona_instance_mint import mint_instance

    seat = mint_instance(persona)
    PersonaInstanceStore().write(replace(seat, workspace_id=workspace_id, **fields))
    return seat.id


def _chat(authority, agent, **named):
    async def made():
        rpc, _ = await authority.client()
        chat = (await rpc("session.create", request_id=uuid.uuid4().hex, source="gui", follow_profile_config=True,
                          **named))["session_id"]
        await _stamped(authority, agent, ACCOUNT)(chat)
        return chat

    authority.identity = _owner()
    return authority.run(made())


def _skill(name, body, policy="explicit"):
    from agent_runtime.install_roots import get_shared_skills_dir

    folder = get_shared_skills_dir() / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {name}\nmetadata:\n  hermes:\n    surfaces: [mission_chat]\n"
        f"    modes: [standard]\n    load_policy: {policy}\n---\n{body}\n",
        encoding="utf-8")


def _people(request):
    return [message["content"] for message in request["messages"] if message["role"] == "user"]


@_with_tools
def test_the_assigned_slot_is_the_agents_folder_and_its_file_its_instructions(persona_turns, workspace):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.workspaces import set_slot_fill

    authority, model, persona = persona_turns
    workspace_id, roots = workspace
    set_slot_fill(workspace_id, "backend", env={"SLOT_WORD": "zebra"}, path_prepend=[])
    agent = _seat(persona, workspace_id)
    chat = _chat(authority, agent)

    def works():
        model.script = [{"tool": "terminal", "args": {"command": "echo $PWD $SLOT_WORD"}}, {"text": "done"}]
        assert authority.turn("go", session_id=chat).outcome == "completed", model.tool_results()
        return json.loads(model.tool_results()[-1])["output"].split()

    (own,) = works()
    assert "ZEBRA" not in json.dumps(model.requests) and own not in roots.values()
    store = PersonaInstanceStore()
    store.write(replace(store.get(agent), assigned_slots=["backend"], primary_slot="backend"))
    assert works() == [roots["backend"], "zebra"]  # a slot given to the agent of a running chat
    assert "ALWAYS SAY ZEBRA." in model.requests[-1]["messages"][0]["content"]
    store.write(replace(store.get(agent), assigned_slots=["other", "backend"], primary_slot="other"))
    assert works() == [roots["other"]]
    system = model.requests[-1]["messages"][0]["content"]
    assert "SAY OKAPI." in system and "ALWAYS SAY ZEBRA." in system
    # A folder the person chose stays the chat's; the agent's instructions come along.
    chat = _chat(authority, agent, cwd=roots["backend"])
    assert works()[0] == roots["backend"] and "SAY OKAPI." in model.requests[-1]["messages"][0]["content"]


@pytest.mark.parametrize("persona_turns", ["toolsets: [file]\ncheckpoints:\n  enabled: true\n"], indirect=True)
def test_a_chats_files_are_read_where_its_turns_work(persona_turns, workspace, tmp_path):  # noqa: F811
    """File history, a reply's changed files and undo, read through the conversation RPCs."""
    from pathlib import Path

    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.chat_turn import chat_folder
    from agent_runtime.install_roots import ensure_install_identity, roots
    from tests.agent_runtime.chat_seed import call

    authority, model, persona = persona_turns
    workspace_id, slots = workspace
    install = ensure_install_identity(roots.store_root()).install_id
    agent, seats, chosen = _seat(persona, workspace_id), PersonaInstanceStore(), tmp_path / "chosen"
    chosen.mkdir()

    def slot(name):
        seats.write(replace(seats.get(agent), assigned_slots=[name], primary_slot=name))

    def ask(operation, chat, **params):
        answer = call(operation, {"install_id": install, "workspace_id": workspace_id, "persona_id": persona.id,
                                  "persona_instance_id": agent, "session_id": chat, "client_scope": ACCOUNT, **params})
        return answer["result"] if "result" in answer else answer["error"]["data"]["reason"]

    def writes(chat, name):
        """The folder and files its reply shows, and the message they are asked by."""
        model.script = [{"tool": "write_file", "args": {"path": name, "content": "x\n"}}, {"text": "done"}]
        turn = authority.turn(session_id=chat)
        assert turn.outcome == "completed", model.tool_results()
        said = ask("turn.changes", chat, client_message_id=turn.message_id)
        return said["workspace_path"], [row["path"] for row in said["files"]], turn.message_id

    def history(chat):
        said = ask("checkpoints", chat)
        return said["workspace_path"], len(said["checkpoints"])

    first = _chat(authority, agent)
    assert ask("checkpoints", first) == "workspace_unavailable"  # nothing written yet: its folder is not made by a look
    own = str(chat_folder(first))
    assert not Path(own).exists()
    assert writes(first, "a.txt")[:2] == (own, ["a.txt"]) and history(first) == (own, 1)
    (snapshot,) = ask("checkpoints", first)["checkpoints"]

    slot("backend")
    # The chat moves with its agent: its former folder's history is not offered as the slot's, nor written there.
    assert history(first) == (slots["backend"], 0)
    assert ask("checkpoint.preview", first, checkpoint=snapshot["hash"]) == "checkpoint_unavailable"
    restore = dict(checkpoint=snapshot["hash"], revision="r", selected_paths=["a.txt"], operation_id="a-restore-operation")
    assert ask("checkpoint.restore", first, workspace_path=own, **restore) == "workspace_changed"
    *shown, asked = writes(first, "b.txt")
    assert shown == [slots["backend"], ["b.txt"]]
    plan = ask("undo.preview", first, client_message_id=asked)
    assert (plan["workspace_path"], [row["path"] for row in plan["files"]]) == (slots["backend"], ["b.txt"])
    second = _chat(authority, agent)  # another chat of the agent shares the folder, not the reply's files
    assert writes(second, "c.txt")[:2] == (slots["backend"], ["c.txt"])
    assert history(second) == history(first)

    # A folder chosen for a chat stays that chat's.
    assert history(_chat(authority, agent, cwd=str(chosen))) == (str(chosen), 0)
    slot("elsewhere")  # not on this computer: the agent works in the chat's own folder again
    assert history(first) == (own, 1)
    restore["revision"] = ask("checkpoint.preview", first, checkpoint=snapshot["hash"])["revision"]
    done = ask("checkpoint.restore", first, workspace_path=own, **restore)
    assert done["success"], done
    assert not Path(own, "a.txt").exists() and Path(slots["backend"], "b.txt").exists()


def test_an_agent_in_a_repository_keeps_its_own_character(persona_turns, workspace, monkeypatch):  # noqa: F811
    """Upstream's coding brief, and its nudges to verify an edit, are for whoever set them for the whole install."""
    from pathlib import Path

    from agent.coding_context import is_coding_context
    from agent_runtime.turn_context import authority_given
    from hermes_constants import get_default_hermes_root

    authority, model, persona = persona_turns
    seat = _seat(persona, workspace[0], assigned_slots=["backend"], primary_slot="backend")
    Path(workspace[1]["backend"], ".git").mkdir()
    nudges, refresh = [], authority_given.refresh_changed_instructions
    # What ``turn_stop_gates`` asks, inside the turn.
    monkeypatch.setattr(authority_given, "refresh_changed_instructions", lambda agent, system: (
        nudges.append(is_coding_context(platform=agent.platform)), refresh(agent, system)))

    def briefed():
        authority.turn("hi", session_id=_chat(authority, seat))
        return "You are a coding agent" in model.requests[-1]["messages"][0]["content"]

    assert not briefed()
    (get_default_hermes_root() / "config.yaml").write_text("agent:\n  coding_context: auto\n", encoding="utf-8")
    assert briefed() and nudges == [False, True]


def test_an_agent_is_told_what_our_app_shows(persona_turns):  # noqa: F811
    """Upstream's text for its own app sends an agent to a pane and widgets Eternia has not."""
    import hashlib

    from agent.prompt_builder import PLATFORM_HINTS
    from hermes_constants import get_default_hermes_root

    authority, model, persona = persona_turns
    seat = _seat(persona, None)

    def told():
        authority.turn("hi", session_id=_chat(authority, seat))
        request = model.requests[-1]
        assert "preview" not in json.dumps(request.get("tools") or [])
        return request["messages"][0]["content"]

    system = told()
    assert "Eternia app chat" in system and not any(word in system for word in ("desktop_preview", "::preview", "Hermes app chat"))
    (get_default_hermes_root() / "config.yaml").write_text("platform_hints:\n  desktop: Answer in haiku.\n", encoding="utf-8")
    assert "Eternia app chat" in (system := told()) and "Answer in haiku." in system
    # Upstream's text changed: read it, put what our chat shows too in ``authority_given.APP_HINT``, then this digest.
    assert hashlib.sha256(PLATFORM_HINTS["desktop"].encode()).hexdigest() == "4222c4ca6bf6d1999c216e46d10523196d780513940e5ee462b3f30437d35290"


@_with_tools
def test_a_worktree_cut_in_a_turn_is_recorded_on_its_slot(persona_turns, workspace):  # noqa: F811
    from agent_runtime.install_roots import ensure_install_identity, roots as install
    from agent_runtime.workspaces.locations import slot_worktrees_path

    authority, model, persona = persona_turns
    ensure_install_identity(install.store_root())
    workspace_id, roots = workspace
    ledger = slot_worktrees_path(workspace_id, "backend")
    commands = ("git init -q . && git -c user.name=n -c user.email=e@x commit -q --allow-empty -m a",
                "git worktree add -q ../cut")
    chat = _chat(authority, _seat(persona, workspace_id, assigned_slots=["backend"], primary_slot="backend"))
    for number, command in enumerate(commands):
        model.script = [{"tool": "terminal", "args": {"command": command}}, {"text": "done"}]
        assert authority.turn("go", session_id=chat, submission_id=f"cut {number}").outcome == "completed"
    wait_for(lambda: ledger.is_file() and "/cut\"" in ledger.read_text(encoding="utf-8"), 30)
    (row,) = [row for path, row in json.loads(ledger.read_text(encoding="utf-8"))["worktrees"].items()
              if path.endswith("/cut")]
    assert chat in row["created_by_turn"] and row["created_by_turn"].endswith("turn:cut_1"), row


def test_a_changed_instruction_file_is_read_at_the_next_turn_and_an_unchanged_one_keeps_the_cache(
        persona_turns, workspace):  # noqa: F811
    from pathlib import Path

    authority, model, persona = persona_turns
    workspace_id, roots = workspace
    chat = _chat(authority, _seat(persona, workspace_id, assigned_slots=["backend"], primary_slot="backend"))
    for number in range(5):
        if number == 3:
            Path(roots["backend"], "AGENTS.md").write_text("ALWAYS SAY QUAGGA.", encoding="utf-8")
        authority.turn(f"message {number}", session_id=chat)
    sent = [body["messages"] for body in model.requests]
    systems = [messages[0]["content"] for messages in sent]
    assert len(set(systems[:3])) == len(set(systems[3:])) == 1  # rebuilt once
    assert "ZEBRA" in systems[2] and "QUAGGA" in systems[3] and "ZEBRA" not in systems[3]
    for before, after in zip(sent, sent[1:]):
        assert after[1:len(before)] == before[1:]  # what was sent is sent again to the byte


@pytest.mark.parametrize("persona_turns", ["compression:\n  protect_first_n: 0\n  protect_last_n: 1\n"], indirect=True)
def test_the_situation_is_whole_once_and_again_when_it_changed_or_was_compressed_away(persona_turns, workspace):  # noqa: F811
    from agent_runtime.agents import PersonaInstanceStore

    authority, model, persona = persona_turns
    agent = _seat(persona, workspace[0], mode="chat")  # an agent's first turn ever sets it
    chat = _chat(authority, agent)

    def told():
        authority.turn("hello", session_id=chat)
        return SITUATION in _people(model.requests[-1])[-1]

    assert [told(), told(), told()] == [True, False, False]
    store = PersonaInstanceStore()
    store.write(replace(store.get(agent), display_name="Another name"))
    assert [told(), told()] == [True, False]
    done = authority.run(_mutate(authority, chat, "compress"))
    assert not done["summary"]["noop"], done
    assert [told(), told()] == [True, False]
    said = [row for row in authority.run(_resumed(authority, chat))["messages"] if row["role"] == "user"]
    authority.run(_mutate(authority, chat, "rewind", target_message_id=said[-2]["row_id"]))
    assert told()  # a message edited or answered again


def test_the_agent_copys_own_required_skills_reach_the_turn(persona_turns, workspace):  # noqa: F811
    from agent_runtime.agents import AgentStore

    authority, model, persona = persona_turns
    for name, policy in (("always", "required_preload"), ("personas", "required_preload")):
        _skill(name, f"BODY OF {name.upper()}", policy)
    AgentStore().save(replace(persona, skills=["local/personas"]))
    chat = _chat(authority, _seat(persona, workspace[0], skill_overrides=["local/always"]))
    authority.turn("one", session_id=chat)
    first = _people(model.requests[-1])[-1]
    assert "BODY OF ALWAYS" in first and "BODY OF PERSONAS" not in first


def test_every_sender_gets_the_old_turns_facts(persona_turns, workspace):  # noqa: F811
    """One composer, which asks nothing about the sender: your phone, another agent and an outsider get what the old
    turn gave them, no more and no less."""
    from agent_runtime.agents import PersonaInstanceStore
    from agent_runtime.turn_context import bound_turn_resolvers
    from agent_runtime.turn_context import render_situational_hud_block

    authority, model, persona = persona_turns
    agent = _seat(persona, workspace[0], assigned_slots=["backend"], primary_slot="backend")
    hud = bound_turn_resolvers().situational_hud(PersonaInstanceStore().get(agent), turn_budget={}, capability={})
    facts = [line for line in render_situational_hud_block(hud).splitlines() if line.startswith("- ")]
    assert len(facts) > 3
    for sender in (_owner(), _phone(ACCOUNT), _PEER):
        chat = _chat(authority, agent)
        authority.identity = sender
        authority.turn("say hi", session_id=chat)
        messages = model.requests[-1]["messages"]
        assert "ALWAYS SAY ZEBRA." in messages[0]["content"]
        assert [line for line in messages[-1]["content"].splitlines() if line.startswith("- ")][:len(facts)] == facts, sender


@pytest.mark.parametrize("persona_turns", [
    "providers:\n  custom:\n    models:\n      test-model:\n        supports_vision: true\n"], indirect=True)
def test_nobody_reads_the_note_as_the_persons_words(persona_turns, workspace):  # noqa: F811
    """Not in the chat, here or on a phone, not in its title, the list's search or what a shared workspace is given;
    nor under a picture, whose message has no place for a note."""
    from agent_runtime.serve_process.gateway_view import device_result
    from agent_runtime.shared_chats.workspace_chat_export import pending_lines
    from persistence_assembly import open_persistence_reader

    authority, model, persona = persona_turns
    chat = _chat(authority, _seat(persona, workspace[0]))
    picture = authority.home / "cache" / "images" / "a.png"
    picture.parent.mkdir(parents=True, exist_ok=True)
    picture.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awA"
                                         "AAABJRU5ErkJggg=="))
    for text, more in (("say hi", {}), ("look at this", {"attachments": [{"path": str(picture), "mime": "image/png"}]})):
        authority.turn(text, session_id=chat, **more)
    said = model.requests[-1]["messages"][-1]["content"]
    assert isinstance(said, list) and "Runtime Situation" in json.dumps(said)
    opened = authority.run(_resumed(authority, chat))
    with open_persistence_reader(authority.home) as db:
        lines, _ = pending_lines(db, chat, {})
        found = {word: len(db.search.search_messages(word)) for word in ("look", "Steering")}
    # ``api_content`` is the field upstream keeps what the model got in; no client of ours reads it.
    shown = [{key: value for key, value in message.items() if key != "api_content"} for message in opened["messages"]]
    for read in (shown, opened.get("title"), device_result("session.resume", opened), lines):
        assert "Situation" not in json.dumps(read) and "runtime_context" not in json.dumps(read)
    assert found == {"look": 1, "Steering": 0}
    assert "say hi" in json.dumps(shown) and "say hi" in json.dumps(lines)
