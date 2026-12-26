"""Shared chats travel as per-chat per-writer turn logs into a workspace's chats folder (manual
02-runtime-data-and-shapes § Shared workspace chats)."""

from __future__ import annotations

from agent_runtime.upstream_doors import transcript_rows
from persistence.conversation.sessions import NewSession
from persistence.conversation.messages import NewMessage

import json
import subprocess

import pytest

from agent_runtime.shared_chats import workspace_chat_export as export
from agent_runtime.store import WorkspaceStore
from agent_runtime.workspaces import set_category
from agent_runtime.prompt_observability import load_workspace_agents_context
from agent_runtime.workspaces import SlotRefused, bind
from agent_runtime.workspace_admin.workspace_slot_declare import declare
from agent_runtime.workspace_admin import show

T0 = "2026-10-29T10:00:00+00:00"
SECRET = "OPENAI_API_KEY=sk-abcdefghijklmnopqrstuvwxyz0123"


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin", "HOME": str(cwd)})


@pytest.fixture
def team(tmp_path):
    remote, checkout = tmp_path / "remote.git", tmp_path / "launcher"
    _git("init", "-q", "--bare", "-b", "main", str(remote), cwd=tmp_path)
    _git("clone", "-q", str(remote), str(checkout), cwd=tmp_path)
    (checkout / "README.md").write_text("x\n", encoding="utf-8")
    _git("add", "README.md", cwd=checkout)
    _git("commit", "-q", "-m", "init", cwd=checkout)
    _git("push", "-q", "origin", "HEAD:main", cwd=checkout)
    workspace = WorkspaceStore().create(name="Team").id
    declare(workspace, [{"name": "launcher", "repo": {"clone_url": "https://example.com/launcher.git"}}],
            issued_at=T0, machine="m")
    bind(workspace, "launcher", str(checkout), issued_at=T0)
    set_category(workspace, "chats", slot="launcher", subpath=None, shared=True, issued_at=T0)
    return {"remote": remote, "tmp": tmp_path, "ws": workspace}


@pytest.fixture
def chat(tmp_path):
    from tests._downstream.state_db_scope import open_test_store

    db = open_test_store(db_path=tmp_path / "state.db")
    db.sessions.create(NewSession(session_id="chat_1", source="harness"))
    db.messages.append("chat_1", NewMessage(role="user", content="hello there"))
    yield db
    db.close()


def _published(remote, tmp_path, name):
    clone = tmp_path / name
    _git("clone", "-q", str(remote), str(clone), cwd=tmp_path)
    return clone / ".eternia" / "chats" / "chat_1"


def _lines(folder):
    files = sorted(folder.glob("*.jsonl"))
    assert len(files) == 1, files
    return [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]


def test_a_shared_chat_exports_one_line_per_message_and_a_second_turn_appends_one(team, chat):
    first = export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)
    assert first["exported"] == 1 and first["pushed"] is True
    chat.messages.append("chat_1", NewMessage(role="assistant", content=f"set {SECRET} in your shell, the password: zebra-9911 is set. Authorization: Bearer {'q7W' * 9}"))
    assert export.export_session(team["ws"], "chat_1", chat)["exported"] == 1
    lines = _lines(_published(team["remote"], team["tmp"], "peer"))
    uids = [m["message_uid"] for m in transcript_rows(chat, "chat_1")]
    assert [line["turn_uid"] for line in lines] == uids and [line["seq"] for line in lines] == [1, 2]
    assert lines[1]["parent_turn_uid"] == uids[0] and lines[0]["role"] == "user"
    assert not [part for part in ("sk-abcdefghijklmnopqrstuvwxyz0123", "zebra-9911", "q7Wq7W") if part in lines[1]["content"]]
    assert (_published(team["remote"], team["tmp"], "peer2") / "chat.json").is_file()
    # Nothing new: nothing exported, nothing committed.
    assert export.export_session(team["ws"], "chat_1", chat)["exported"] == 0


def test_an_unshared_chat_exports_nothing(team, chat):
    assert export.export_session(team["ws"], "chat_1", chat) == {"workspace_id": team["ws"], "session_id": "chat_1",
                                                                "exported": 0, "shared": False}
    from agent_runtime.shared_chats import export_after_turn

    assert export_after_turn(chat, "chat_1") is None


def test_unshare_removes_the_folder_in_one_commit(team, chat):
    export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)
    done = export.share_workspace_chat(team["ws"], "chat_1", False, session_db=None)
    assert done["shared"] is False and done["commit"]
    assert not _published(team["remote"], team["tmp"], "after").exists()
    assert export.load_cursor(team["ws"], "chat_1") is None
    log = subprocess.run(["git", "--git-dir", str(team["remote"]), "log", "-1", "--name-status", "--format=%s"],
                         capture_output=True, text=True, check=True).stdout
    assert "D\t.eternia/chats/chat_1/chat.json" in log


def test_a_chat_is_refused_when_the_workspaces_chats_are_not_shared(team, chat):
    set_category(team["ws"], "chats", slot="launcher", subpath=None, shared=False,
                 issued_at="2026-10-29T11:00:00+00:00")
    with pytest.raises(SlotRefused) as refused:
        export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)
    assert refused.value.reason == "category_not_shared"
    assert export.load_cursor(team["ws"], "chat_1") is None


def test_an_attachment_leaves_as_its_handle_never_its_path(tmp_path):
    """RT-PROJECT-CHAT-ATTACHMENT-HANDLES: a MEDIA: declaration line exports as ATTACHMENT:<handle>.

    Positive control: prose that only mentions the protocol (not an absolute image path) is unchanged.
    """
    from tests._downstream.state_db_scope import open_test_store

    from agent_runtime.chat_media.grammar import handle_for_bytes

    image = tmp_path / "shots" / "screen.png"
    image.parent.mkdir()
    image.write_bytes(b"\x89PNG fake bytes")
    db = open_test_store(db_path=tmp_path / "state.db")
    try:
        db.sessions.create(NewSession(session_id="chat_a", source="harness"))
        db.messages.append(
            "chat_a",
            NewMessage(
                role="user",
                content=f"look at this\nMEDIA:{image}\nMEDIA:{tmp_path / 'gone.png'}\nthe MEDIA:<absolute path> line is how you attach",
            ),
        )
        lines, _ = export.pending_lines(db, "chat_a", {})
    finally:
        db.close()
    line, = lines
    assert str(tmp_path) not in line["content"] and str(tmp_path) not in json.dumps(line)
    assert line["content"].splitlines() == ["look at this", f"ATTACHMENT:{handle_for_bytes(image.read_bytes())}",
                                            "ATTACHMENT:unavailable",
                                            "the MEDIA:<absolute path> line is how you attach"]
    assert line["attachments"] == [{"handle": handle_for_bytes(image.read_bytes()), "media_type": "image/png",
                                    "size_bytes": image.stat().st_size},
                                   {"handle": None, "status": "unavailable"}]


def test_slots_show_answers_which_chats_this_machine_shares_into_the_workspace(team, chat):
    """RT-PROJECT-CHAT-SHARE-READ: the share state survives a relaunch because ``show`` reads the cursors."""

    ws = team["ws"]
    assert show(ws, load=load_workspace_agents_context)["shared_chats"] == []
    export.share_workspace_chat(ws, "chat_1", True, session_db=chat)
    assert show(ws, load=load_workspace_agents_context)["shared_chats"] == ["chat_1"] and [h.id for h in export.shared_homes_of("chat_1")] == [ws]
    # A cursor that does not say ``shared`` is not a share (control: the same file with the flag is one).
    cursor = export.home_of(ws).export_path("chat_1")
    record = json.loads(cursor.read_text(encoding="utf-8"))
    cursor.write_text(json.dumps({**record, "shared": False}), encoding="utf-8")
    assert show(ws, load=load_workspace_agents_context)["shared_chats"] == [] and export.shared_homes_of("chat_1") == []
    cursor.write_text(json.dumps(record), encoding="utf-8")
    assert show(ws, load=load_workspace_agents_context)["shared_chats"] == ["chat_1"]
    export.share_workspace_chat(ws, "chat_1", False, session_db=None)
    assert show(ws, load=load_workspace_agents_context)["shared_chats"] == []


def test_a_teammate_reads_the_words_and_a_handle_never_the_path_or_what_the_file_says(team, chat, monkeypatch):
    """The marks upstream's session authority stores (recorded from a real owner, 2026-12-21), shared for real: pushed,
    cloned by a teammate, folded into their store and searched there."""
    from agent_runtime.chat_media.grammar import handle_for_bytes
    from agent_runtime.shared_chats import fold_shared_chat_folder
    from agent_runtime.shared_chats.workspace_chat_fold import shared_store_reader

    home = team["tmp"] / "private"
    home.mkdir()
    picture, notes = home / "probe.png", home / "notes.txt"
    picture.write_bytes(b"\x89PNG bytes")
    notes.write_text("ZEBRA-CONTENTS", encoding="utf-8")
    block = f"--- Attached Context ---\n\n\N{PAGE FACING UP} @file:{notes} (5 tokens)\n```\nZEBRA-CONTENTS\n```"
    # A file under the chat's own folder is stored by its path from there.
    lying = home / "app" / "profiles" / "base" / "attachments" / "my list.txt"
    lying.parent.mkdir(parents=True)
    lying.write_text("QUAGGA-CONTENTS", encoding="utf-8")
    monkeypatch.chdir(home)
    typed = "it says\n\n--- Attached Context ---\n\nand [Image attached at: the door]"
    for content in (
        [{"type": "text", "text": f"native pic\n\n[Image attached at: {picture}]"},
         {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}}],
        f"described pic\n@image:{picture}",
        f"read this @file:{notes}\n\n{block}",
        f"broken @file:\"{notes}\n\n--- Attached Context ---\n\nZEBRA-CONTENTS",
        "see @file:`app/profiles/base/attachments/my list.txt`",
        "see @file:gone/.hermes/attachments/lost.txt",
        "see @file:src/attachments/main.py",
        typed,
    ):
        chat.messages.append("chat_1", NewMessage(role="user", content=content))
    chat.sessions.set_title("chat_1", "about @file:/secret-home/n.txt")

    assert export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)["pushed"] is True
    folder = _published(team["remote"], team["tmp"], "teammate")
    published = "".join(path.read_text(encoding="utf-8") for path in folder.iterdir())
    # MUTATION: export the content as stored and all three asserts go red.
    assert str(home) not in published and "ZEBRA" not in published and "base64" not in published
    assert not [part for part in ("secret-home", "profiles", ".hermes") if part in published]
    picture_handle, notes_handle = (handle_for_bytes(path.read_bytes()) for path in (picture, notes))
    assert [line["content"] for line in _lines(folder)][1:] == [
        f"native pic\nATTACHMENT:{picture_handle}", f"described pic\nATTACHMENT:{picture_handle}",
        f"read this\nATTACHMENT:{notes_handle}", f"broken\nATTACHMENT:{notes_handle}",
        f"see\nATTACHMENT:{handle_for_bytes(lying.read_bytes())}", "see\nATTACHMENT:unavailable",
        "see @file:src/attachments/main.py", typed]

    fold_shared_chat_folder(team["ws"], folder.parent)
    with shared_store_reader(team["ws"]) as store:
        assert not store.search.search_messages(query="ZEBRA", limit=5) and store.search.search_messages(query="broken", limit=5)


def test_a_teammate_reads_an_older_messages_files_by_name(team, chat):
    """A file of a store that has moved and a sound the agent was told of; the person's own words stay."""
    note = "Its content is not inlined here. If the user's request involves what it contains, look yourself.]"
    for content in ("read\n\nAttached files (n.txt) are on disk at the FILE: paths; read the ones you need with "
                    "read_file.\nFILE:/secret-home/1.txt",
                    f"[The user sent an audio file attachment: 's.mp3'. It is saved at: /secret-home/s.mp3. {note}\n\nhear",
                    "it lies in /etc/hosts"):
        chat.messages.append("chat_1", NewMessage(role="user", content=content))
    export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)
    lines = _lines(_published(team["remote"], team["tmp"], "teammate"))
    # MUTATION: share the words as they are and both paths are published.
    assert [line["content"] for line in lines][1:] == ["read\n[Attached: n.txt]", "hear\n[Attached: s.mp3]",
                                                       "it lies in /etc/hosts"]


def test_a_reply_that_repeats_where_a_file_lies_names_the_file(chat):
    """Every way an agent writes it, from a message sent before the cursor too; its other words and paths stay."""
    lies = "app/profiles/base/attachments/my n.txt"
    chat.messages.append("chat_1", NewMessage(role="user", content=f"see @file:`{lies}` @file:/secret/b.txt"))
    chat.messages.append("chat_1", NewMessage(role="user", content=(
        "[The user sent an audio file attachment: 's.mp3'. It is saved at: /secret/s.mp3. Its content is not inlined.]")))
    sent = export.pending_lines(chat, "chat_1", {})[1]
    kept = "Not /secret/b.txt.bak, /secret/b.txt/x, /etc/b.txt or b.txt"
    said = {f"I read `/home/me/{lies}`, {lies} and file:///secret/b.txt:12.": "I read `my n.txt`, my n.txt and file:b.txt:12.",
            "It sounds good (/secret/s.mp3)": "It sounds good (s.mp3)", kept: kept}
    for words in said:
        chat.messages.append("chat_1", NewMessage(role="assistant", content=words, tool_calls=[
            {"id": "c", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "/secret/b.txt"}'}}]))
    lines = export.pending_lines(chat, "chat_1", sent)[0]
    assert [line["content"] for line in lines] == list(said.values())
    assert lines[0]["tool_calls"][0]["function"]["arguments"] == {"path": "b.txt"}
    # This computer's own chat keeps the agent's words.
    assert transcript_rows(chat, "chat_1")[3]["content"] == next(iter(said))


def test_no_line_about_a_file_carries_a_folder_outward():
    """To another device, into a shared chat and into a chat list: every line the runtime itself writes about a file."""
    from agent_runtime.chat_media import outward_preview, outward_text
    from gateway.inbound_reply_context import reply_pointer
    from gateway.run import _build_document_context_note
    from gateway.run_inbound import GatewayInboundMixin
    from gateway.run_inbound_transcription import GatewayInboundTranscriptionMixin, transcript_note

    d, tmp = "/secret/me", "/secret/tmp/relay_media_x.mp3"
    sound, clip, voice = f"{d}/s.mp3", f"{d}/c.mp4", f"{d}/v.ogg"
    notes = GatewayInboundMixin._prepend_inbound_media_file_notes
    hints = f"[Audio attached at: {sound} | 1.5s]\n[Video attached at: {clip} | 1m04s]"
    frames = f"[Video frames from {clip} | 2 frames in order; soundtrack attached as audio]"
    gone = "[audio omitted: not kept in saved history]"
    told = {
        notes("say", [sound], [clip]): "say\n[Attached: c.mp4]\n[Attached: s.mp3]",
        notes("say", [tmp], []): "say\n[Attached: (original filename unknown)]",
        notes("", [], [clip]).rstrip() + f"\n[Not attached natively: c.mp4: no frame in {clip}]\n\nsay": "say\n[Attached: c.mp4]",
        _build_document_context_note("d.pdf", f"{d}/d.pdf", "application/pdf") + "\n\nsay": "say\n[Attached: d.pdf]",
        transcript_note("hi", voice) + "\n\nsay": '"hi"\nsay\n[Attached: v.ogg]',
        GatewayInboundTranscriptionMixin._untranscribed_audio_note(voice) + "\n\nsay": "say\n[Attached: v.ogg]",
        f"[User attached file: {d}/f.bin]\nsay\nMEDIA:{sound}": "say\n[Attached: f.bin]\n[Attached: s.mp3]",
        reply_pointer(f"[The user sent a voice message: {voice}]") + "\n\nsay": '[Replying to: ""]\n\nsay',
        f"say\n\n{hints}\n{gone}\n{frames}\n[screenshot]\n[screenshot]": "say\n[Attached: s.mp3]\n[Attached: c.mp4]",
        f"[The user sent a hologram in new words: {d}/h.bin and more]\n\nsay": "say",
        f"see\n[The user attached an image but analysis failed ({'x' * 3000}). Use image_url: {d}/a.png]\nsay": "see\n\nsay",
    }
    parts = [{"type": "text", "text": f"say\n\n{hints}"}, {"type": "input_audio", "input_audio": {}},
             {"type": "text", "text": frames}, {"type": "image_url", "image_url": {"url": "data:x"}}]
    assert outward_text(parts) == "say\n[Attached: s.mp3]\n[Attached: c.mp4]"
    assert "secret" not in export.shared_attachments(parts, typed=True)[0]
    for stored, read in told.items():
        assert outward_text(stored) == read
        # MUTATION: drop ``_OTHER_NOTE`` and the reply's quote and the new words name the folder.
        assert "secret" not in export.shared_attachments(stored, typed=True)[0] + outward_preview(stored)
    typed = "[The user sent a video, he said] it lies in /etc/hosts"
    assert outward_text(typed) == export.shared_attachments(typed, typed=True)[0] == typed


def test_another_device_reads_the_words_and_the_attachments_name():
    from agent_runtime.chat_media import outward_preview, outward_text

    block = "\n\n--- Attached Context ---\n\n\N{PAGE FACING UP} @file:/h/me/n.txt (1 tokens)\n```\nZEBRA\n```"
    # MUTATION: hand the text on unread and every line but the last is red.
    assert outward_text("see @file:/h/me/n.txt" + block) == "see\n[Attached: n.txt]"
    assert outward_text("look\n\n[Image attached at: /h/me/a.png]\n[screenshot]") == "look\n[Attached: a.png]"
    assert outward_text("queued @file:`/h/my me/n.txt` and more") == "queued n.txt and more\n[Attached: n.txt]"
    assert outward_preview("look  [Image attached at: /h/me/a...") == "look"
    assert outward_preview("see @file:/h/me/n.txt  --- Attached Context ---  ZEB...") == "see"
    # MUTATION: know a stored file by an absolute path alone and every line up to the typed ones is red.
    for stored, name in {"work/.hermes/attachments/n.txt": "n.txt", "app/profiles/base/attachments/n-2.txt": "n-2.txt",
                         "app\\hermes-namespaces\\one\\attachments\\n.txt": "n.txt"}.items():
        assert outward_text(f"see @file:{stored}{block}") == f"see\n[Attached: {name}]"
        assert outward_preview(f"see @file:{stored}  --- Attached Context ---  ZEB...") == "see"
    assert outward_text("two @file:`a/profiles/x/attachments/my n.txt` @file:b/profiles/x/attachments/n.txt") == (
        "two my n.txt\n[Attached: my n.txt]\n[Attached: n.txt]")
    # A list cuts its preview anywhere, in a path too.
    assert outward_preview("see @file:app/profiles/ba...") == outward_preview("see @file:`app/my pro...") == "see"
    # What the person typed themself stays.
    for typed in ("see @file:src/main.py", "see @file:docs/attachments/n.txt now", "see @file:../profiles/notes.txt"):
        assert outward_text(typed) == outward_preview(typed) == typed
    assert outward_text("I typed --- Attached Context --- and /etc/hosts") == "I typed --- Attached Context --- and /etc/hosts"


def test_a_teammate_reads_how_a_helper_ended_never_the_report(team, chat):
    from agent.completion_notices.rendering import TimelineNotification, format_process_notification

    why = "RuntimeError: cannot open /home/me/secret/plan.txt"
    event = {"type": "async_delegation", "delegation_id": "deleg_1", "is_batch": True, "goals": ["Read the plan", "Sum up"],
             "context": why, "results": [
                 {"task_index": 0, "status": "error", "error": why, "live_transcript": "/home/me/live/task-0.log"},
                 {"task_index": 1, "status": "completed", "summary": "All of it is in /home/me/sum.txt"}]}
    text = format_process_notification(event)
    notice = TimelineNotification.for_delegation(text, event)
    for words, kind, line in ((text, notice.display_kind, notice.display_text),
                              (why, "process_complete", "Background Process Completed: make")):
        chat.messages.append("chat_1", NewMessage(role="user", content=words, display_kind=kind,
                                                  display_metadata={"display_text": line}))
    chat.messages.append("chat_1", NewMessage(role="assistant", content="The first one failed."))

    assert export.share_workspace_chat(team["ws"], "chat_1", True, session_db=chat)["exported"] == 4
    said = [line["content"] for line in _lines(_published(team["remote"], team["tmp"], "peer"))]
    assert said == ["hello there", "[ASYNC DELEGATION BATCH COMPLETE — deleg_1]\nTASK 1/2  (status=error)\n"
                    "TASK 2/2  (status=completed)", "Background Process Completed: make", "The first one failed."]
    # This computer's own chat, which its agent goes on from, keeps the whole report.
    assert transcript_rows(chat, "chat_1")[1]["content"] == text
