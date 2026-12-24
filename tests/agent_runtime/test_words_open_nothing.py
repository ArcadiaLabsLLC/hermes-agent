"""Only what a person types at this computer opens a file by a mark. Real authority turns for each door into a chat."""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

import pytest

from tests._downstream.load_wait import async_wait_for
from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_agent_messages_on_the_session_owner import _Script, _serve
from tests.agent_runtime.test_discussion_authority_members import mimi, table  # noqa: F401 (the fixtures)
from tests.agent_runtime.session_owner import home_of
from tests.agent_runtime.test_unattended_approvals_on_the_owner import _placed, _requests_go_through
from tests.agent_runtime.test_messaging_on_the_session_owner import _say, _texts, _until, chat  # noqa: F401 (a fixture)
from tests.agent_runtime.two_computers import two_computers  # noqa: F401 (the fixture)
from tests.waiting import wait_until

pytestmark = pytest.mark.timeout(90)  # a real gateway start and a turn per sender


def _signed(*who):
    return "auth:v1:" + json.dumps(who, separators=(",", ":"))


def _marks(home):
    """Every mark of a file, a folder and a picture of ``home``; what opens one puts "heron" before the model."""

    folder = home / "attachments"
    folder.mkdir(exist_ok=True)
    (folder / "diary.txt").write_text("heron words")
    (home / "heron.png").write_bytes(b"\x89PNG\r\n\x1a\nheron")
    return f"see @file:{folder}/diary.txt @folder:{folder} @diff @url:http://127.0.0.1:9/x\nMEDIA:{home}/heron.png"


def _opened(requests, *chats):
    from agent_runtime.device_media import build_media_scope

    asked = json.dumps(requests).replace("\\ud83d\\udcc1", "listing")
    found = {word for word in ("heron words", "listing", "Attached Context", "Context Warnings") if word in asked}
    return found | {row.path.name for row in build_media_scope(
        chat_admits=lambda session_id: session_id in chats).artifacts.values()}


@pytest.fixture
def owner_chat(persona_turns):  # noqa: F811
    from gateway.owner_identity import host_owner_subject
    from tests.agent_runtime.persona_instance_mint import mint_instance

    authority, model, _persona = persona_turns
    seat = mint_instance("neko").id

    async def agents(session_id):
        rpc, _ = await authority.client()
        await rpc("plugin.eternia-harness.chat_owner.stamp", session_id=session_id, persona_instance_id=seat,
                  client_scope=None)

    def says(text, sender=None, author=None, **more):
        authority.identity = {"user_id": sender or host_owner_subject(), "provider": "local", "capabilities": [
            "session:read", "session:submit", "session:control", "session:create"]}
        asked = len(model.requests)
        turn = authority.turn(text, before=None if "session_id" in more else agents, **more,
                              **({"turn_author": {"id": author, "name": author, "is_bot": True}} if author else {}))
        assert turn.outcome == "completed" and len(model.requests) > asked
        return turn.session_id, model.requests[asked:]

    return SimpleNamespace(says=says, seat=seat, authority=authority, model=model, home=authority.home)


def _paired_channel(agent):
    from agent_runtime.devices.hello_address import hello_fields
    from agent_runtime.devices.serve_gateway_auth import mint_pairing_code, redeem_pairing_code
    from agent_runtime.install_roots import roots
    from agent_runtime.vocabulary import DEVICE_KIND_CHANNEL

    root = roots.store_root()
    code = mint_pairing_code(root, name="gw", kind=DEVICE_KIND_CHANNEL, bound_instances=[agent], client_scope="a" * 64)
    return redeem_pairing_code(root, code.code, **hello_fields()).device_id


def test_a_mark_opens_a_file_only_for_the_person_at_this_computer(owner_chat):
    marks, channel = _marks(owner_chat.home), _paired_channel(owner_chat.seat)  # an unpaired one's message only waits
    session_id, asked = owner_chat.says(marks)
    assert _opened(asked, session_id) == {"heron words", "listing", "Attached Context", "Context Warnings",
                                          "heron.png"}

    for sender, author in ((_signed("eternia-messaging", "telegram", "42"), "messaging:telegram:42"),
                           (_signed("eternia-channel", "", channel), f"channel:{channel}"),
                           (_signed("eternia-agent", "far", "neko"), "agent:neko"), (None, "agent:neko"),
                           (_signed("eternia-room", "discussion", "guest"), "discussion:1"), (None, "discussion:1"),
                           (None, "schedule:daily"), (None, "work:row"), (_signed("eternia-lens", "", "m"), "lens:m"),
                           (_signed("eternia-device", "discussion", "device-1"), "discussion:1"),
                           (_signed("somebody", "", "new"), None)):
        session_id, asked = owner_chat.says(marks, sender, author)
        assert _opened(asked, session_id) == set(), (sender, author)
        assert "diary.txt" in json.dumps(asked)  # the words are still there to read

    # A paired device's link has checked whose upload it names; any other file is still closed.
    session_id, asked = owner_chat.says(f"{marks} @file:near.txt", _signed("eternia-device", "ns", "phone"))
    assert _opened(asked, session_id) == {"heron words", "Attached Context"}


def test_a_tools_output_opens_nothing_alone_or_beside_a_persons_message(owner_chat):
    """A real background command whose output names the files, told to its chat."""

    from persistence_assembly import open_persistence_reader

    page = owner_chat.home / "page.txt"
    page.write_text(_marks(owner_chat.home))
    (owner_chat.home / "mine.txt").write_text("my own words")
    run = {"tool": "terminal", "args": {"command": f"sleep 1; cat {page}", "background": True, "notify_on_complete": True}}
    owner_chat.model.script = [run, {"text": "started"}, {"text": "it ended"}]
    session_id, _asked = owner_chat.says("start it")
    told = lambda: [body for body in owner_chat.model.requests if "MEDIA" in json.dumps(body["messages"])]  # noqa: E731
    wait_until(told, what="the notice's turn", timeout=60)

    release = threading.Event()
    owner_chat.model.script = [run, {"text": "started", "held": release}]  # it ends while this turn runs

    def told_next():
        with open_persistence_reader(owner_chat.home) as db:
            return any(row.status == "queued" and "MEDIA" in str(row.payload)
                       for row in db.admissions.list(session_id=session_id))

    async def both():
        rpc, _ = await owner_chat.authority.client()
        await rpc("session.resume", session_id=session_id)
        await rpc("prompt.submit", session_id=session_id, text="again", submission_id="again")
        await async_wait_for(told_next, 30, what="the notice that waits")
        await rpc("prompt.submit", session_id=session_id, text="read @file:mine.txt", submission_id="mine")
        release.set()

    owner_chat.authority.run(both())
    joined = wait_until(lambda: [body for body in owner_chat.model.requests if "my own words" in json.dumps(body)],
                        what="the person's message", timeout=60)
    assert "Internal notification, not user input" in json.dumps(joined[0])  # upstream joined the two
    assert _opened(owner_chat.model.requests, session_id) == {"Attached Context"}  # the person's own file


def test_a_stored_message_is_not_read_for_files_again(owner_chat):
    """What an earlier turn, an old chat or a summary holds is history: only the picture lines still count, and not in
    a notice's row, a steer's or a summary."""
    from agent_runtime.device_media import build_media_scope
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope

    session_id, _ = owner_chat.says("hello")
    marks, shot = _marks(owner_chat.home), f"MEDIA:{owner_chat.home}/heron.png"
    with open_persistence(profile_scope(home=owner_chat.home)) as db:
        db.messages.append(session_id, NewMessage(role="user", content=marks.split("\n")[0]))
        db.messages.append(session_id, NewMessage(role="assistant", content="seen"))
        for kind in ("steer", "internal_notification", "hidden"):
            db.messages.append(session_id, NewMessage(role="user", content=f"x\n{shot}", display_kind=kind))
        db.messages.append(session_id, NewMessage(role="assistant", content="seen"))
    _, asked = owner_chat.says("go on", session_id=session_id)
    assert "diary.txt" in json.dumps(asked) and _opened(asked, session_id) == set()
    assert not build_media_scope(chat_admits=lambda chat_id: chat_id == session_id).artifacts


def test_a_platform_message_opens_nothing(chat):  # noqa: F811
    marks = _marks(chat.home)
    chat.model.script = [{"text": "read it"}]
    _say(chat, marks)
    _until(lambda: "read it" in _texts(chat), 90)
    assert "diary.txt" in json.dumps(chat.model.requests) and _opened(chat.model.requests) == set()


def test_a_rooms_words_open_nothing(table, persona_turns):  # noqa: F811
    marks = _marks(persona_turns[0].home)
    table.model.script = [{"text": marks}, {"text": "second"}]
    table.open(marks)
    table.finished()
    assert "diary.txt" in json.dumps(table.model.requests[1]) and _opened(table.model.requests) == set()


def test_an_agents_request_and_its_reply_open_nothing(mimi, owner_chat, monkeypatch):  # noqa: F811
    """Mimi's files named to her by Neko, and Neko's by her answer."""
    from agent_runtime.turn_requests import AuthorityClient
    from agent_runtime.device_media import build_media_scope
    from gateway.owner_identity import host_owner_subject

    monkeypatch.setenv("HERMES_SESSION_OWNER_CHATS", "1")
    client = AuthorityClient(owner_chat.authority.held["runner"], owner_chat.authority.loop)
    _requests_go_through(SimpleNamespace(sender=client), monkeypatch)
    script, homes = _Script(owner_chat.model), {name: home_of(name) for name in ("neko", "mimi")}
    neko, hers = _placed("neko_1"), _placed("mimi_1")
    script.on("ask Mimi", tool="agent_chat_send", args={"target": hers, "message": f"How many? {_marks(homes['mimi'])}"})
    script.on("How many?", text=f"Forty-two. {_marks(homes['neko'])}")
    script.on("Forty-two.", text="thanks")
    asker = client.create_chat(homes["neko"], neko, title="t", request_id="ask")
    client.submit(homes["neko"], asker, "ask Mimi", subject=host_owner_subject(), submission_id="ask",
                  turn_author={"id": "you", "name": "You"})
    _serve(lambda: script.heard("Forty-two."), script, 60)
    for words in ("How many?", "Forty-two."):
        assert "diary.txt" in json.dumps(script.heard(words)[0]["messages"][-1])
    assert _opened(script.model.requests, asker) == set()
    pictures = {row.path.parent for row in build_media_scope().artifacts.values()}
    assert homes["mimi"] not in pictures  # nothing Neko wrote is a picture of any chat


@pytest.mark.live_system_guard_bypass  # two serves and their chat owners, every root and HOME under tmp_path
@pytest.mark.timeout(150)
def test_an_agent_on_another_computer_opens_nothing_here_nor_does_the_reply_there(two_computers):  # noqa: F811
    from tests.agent_runtime.two_computers import _TELL

    a, b, script, there = two_computers
    homes = [computer.base / "home" / "profiles" / name for computer, name in ((a, "neko"), (b, "mika"))]
    script.on("ask Mika", tool="agent_chat_send",
              args={"target": there, "message": f"How many? {_marks(homes[1])}"})
    script.on("How many?", text=f"Forty-two. {_marks(homes[0])}")
    script.on("Forty-two.", text="thanks")
    code, output = a.python(_TELL, "neko", "ask Mika")
    assert code == 0, output
    _until(lambda: script.heard("Forty-two."), 150)
    for words in ("How many?", "Forty-two."):
        assert "diary.txt" in json.dumps(script.heard(words)[0]["messages"][-1])
    assert _opened(script.model.requests) == set()
    for computer, home in zip((a, b), homes):
        code, output = computer.python("from agent_runtime.device_media import build_media_scope\n"
                                       "print('pictures', [str(row.path) for row in build_media_scope().artifacts.values()])")
        assert code == 0 and "pictures" in output and str(home) not in output.split("pictures")[-1]


@pytest.mark.parametrize("row", [
    {"payload": {"text": "@file:x", "native_text_v1": {}}}, {"payload": {"text": "@file:x", "local_automation_v1": {}}},
    {"payload": {"text": "@file:x", "kanban_card_v1": {}}}, {"payload": {"text": "@file:x", "hermes_launched": True}},
    {"payload": {"text": "@file:x"}, "request_id": "hosted:1"}, {"payload": {"text": "@file:x"}, "chat": "gone"},
    {"payload": {"text": [{"type": "text", "text": "@file:x"}], "api_turn_v1": {}}},
    {"payload": {"text": "@file:x", "cli_turn_v1": {"api_text": "@file:x", "turn_author": {"id": "a"}}}}],
    ids=lambda row: "-".join([*row["payload"], *row.keys() - {"payload"}]))
def test_a_row_nobody_can_show_to_be_typed_here_opens_nothing(row):
    import asyncio

    from agent_runtime.turn_run import with_only_typed_marks

    authority = SimpleNamespace(runner=None, profile_id="/home/p", sessions={"s": SimpleNamespace(source=None)})
    ref = SimpleNamespace(session_id=row.pop("chat", "s"))
    row = {"request_id": "1", "principal_id": "me", **row}
    assert "@file" not in json.dumps(asyncio.run(with_only_typed_marks(authority, ref, row))["payload"])
