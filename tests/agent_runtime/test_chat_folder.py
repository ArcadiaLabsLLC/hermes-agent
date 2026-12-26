"""Which folder a chat works in: a short one of its own, or the one it had before the short names."""
import os
from pathlib import Path

import pytest

from agent_runtime.chat_turn import chat_folder, chat_folder_path_for
from agent_runtime.chat_turn.locations import former_chat_folder
from agent_runtime.install_roots import store_root

pytestmark = pytest.mark.timeout(30)

LONG = "personainst_" + "a" * 108  # as long as an agent copy's id gets


def _works_in(agent: str, chat: str) -> Path:
    return Path(chat_folder_path_for(agent, chat))


def _left(folder: Path, *names: str) -> Path:
    folder.mkdir(parents=True)
    for name in names:
        (folder / name).write_text("mine", encoding="utf-8")
    return folder


def test_a_chats_folder_is_short_whatever_the_agent_is_called():
    for agent in ("personainst_qa", LONG, "../../x"):
        folder = _works_in(agent, f"persona_chat_{agent}_0123456789ab")
        assert folder.parent == store_root() / "chat_folders" / "c"
        assert len(folder.name) == 26 and not folder.exists(), "a path; only a turn that works there makes it"


def test_a_chat_goes_on_in_the_folder_it_has():
    """Also under another copy of its agent: the copy's name stood in the path, so the files stayed behind."""
    chat = "local-" + "0" * 64
    folder = _left(former_chat_folder("personainst_qa", chat), "notes.md")
    _left(former_chat_folder("personainst_qa", "local-" + "1" * 64), "another.md")
    assert _works_in("personainst_qa", chat) == _works_in("personainst_qa_agent_2", chat) == folder
    assert _works_in("personainst_qa", "local-" + "2" * 64) == chat_folder("local-" + "2" * 64)


def test_an_empty_folder_gives_way_to_the_one_with_the_files(caplog):
    """A chat that moved has two; neither is merged, moved or removed, and the log says which it works in."""
    chat = "local-" + "0" * 64
    before, now = (former_chat_folder(agent, chat) for agent in ("personainst_qa", "personainst_qa_agent_2"))
    _left(before, "notes.md")
    _left(now)
    with caplog.at_level("INFO"):
        assert _works_in("personainst_qa_agent_2", chat) == before
    assert f"works in personainst_qa/{chat}; its folders here: personainst_qa_agent_2/{chat}, personainst_qa/{chat}" in caplog.text
    (now / "newer.md").write_text("mine", encoding="utf-8")
    assert _works_in("personainst_qa_agent_2", chat) == now
    assert [path.name for path in (*before.iterdir(), *now.iterdir())] == ["notes.md", "newer.md"]


def test_a_short_folder_counts_again_after_a_way_back(caplog):
    """The older version gave the chat an empty folder of the old kind, or one it then worked in; that one is named."""
    chat = "local-" + "0" * 64
    short, older = _left(chat_folder(chat), "notes.md"), _left(former_chat_folder("personainst_qa", chat))
    with caplog.at_level("INFO"):
        assert _works_in("personainst_qa", chat) == short
    (older / "later.md").write_text("mine", encoding="utf-8")
    assert _works_in("personainst_qa", chat) == short
    assert f"works in c/{short.name}; its folders here: c/{short.name}, personainst_qa/{chat}" in caplog.text


def test_no_later_chat_joins_a_shared_folder():
    """The ids of a long-named agent's chats were cut alike, so its chats worked in one folder. They go on so; one made
    since has its own, and no other agent's chat is led there."""
    from agent_runtime.chat_binding.persona_chat_durability import ensure_durable_persona_chat_root
    from agent_runtime.serve_process.boot_sweeps import run_boot_sweeps

    old, later = [f"persona_chat_{LONG}_{number:012x}" for number in range(2)], f"persona_chat_{LONG}_{2:012x}"
    shared = _left(former_chat_folder(LONG, old[0]), "ours.md")
    assert shared == former_chat_folder(LONG, later)
    for chat in old:
        ensure_durable_persona_chat_root(chat, persona_id="qa")
    run_boot_sweeps(lambda _step: None)
    ensure_durable_persona_chat_root(later, persona_id="qa")
    run_boot_sweeps(lambda _step: None)

    assert [_works_in(LONG, chat) for chat in old] == [shared, shared]
    assert _works_in(LONG, later) == chat_folder(later) != chat_folder(old[0])
    # MUTATION: also look under other copies and an old chat that its agent's copy took over works in these files.
    assert _works_in("personainst_other", old[0]) == chat_folder(old[0])


def test_a_folder_cut_names_share_is_kept():
    """Two chats of a long-named agent work in one folder: deleting one deletes the other's files."""
    from agent_runtime.chat_turn import delete_chat_files

    old = [f"persona_chat_{LONG}_{number:012x}" for number in range(2)]
    shared = _left(former_chat_folder(LONG, old[0]), "ours.md")
    own = _left(chat_folder(old[0]), "mine.md")
    assert delete_chat_files(old[0])
    assert (shared / "ours.md").is_file() and not own.exists()


@pytest.mark.skipif(os.name == "nt", reason="a symbolic link needs a right there")
def test_nothing_a_link_leads_to_is_deleted(tmp_path):
    """The chat's folder, or the one all chats' are in, is itself a link to a person's folder."""
    from agent_runtime.chat_turn import delete_chat_files

    mine = _left(tmp_path / "mine", "notes.md")
    folder = chat_folder("local-1")
    folder.parent.mkdir(parents=True)
    folder.symlink_to(mine, target_is_directory=True)
    assert delete_chat_files("local-1") and (mine / "notes.md").is_file()

    folder.unlink()
    folder.parent.rmdir()
    _left(tmp_path / "elsewhere" / folder.name, "notes.md")
    folder.parent.symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    assert delete_chat_files("local-1") and (tmp_path / "elsewhere" / folder.name / "notes.md").is_file()


def test_the_chat_folder_rung_is_created_when_reached(tmp_path):
    from agent_runtime.chat_turn import WORKDIR_SOURCE_CHAT_FOLDER, resolve_mission_chat_workdir

    folder = tmp_path / "chat_folders" / "inst" / "chat"
    resolved = resolve_mission_chat_workdir(chat_folder_path=str(folder))
    assert (resolved.source, resolved.path) == (WORKDIR_SOURCE_CHAT_FOLDER, str(folder.resolve()))
    assert folder.is_dir()


def test_a_rung_above_wins_and_the_chat_folder_is_never_created(tmp_path):
    from agent_runtime.chat_turn import WORKDIR_SOURCE_PERSONA_REPO_SCOPE, resolve_mission_chat_workdir

    repo, folder = tmp_path / "repo", tmp_path / "chat_folders" / "inst" / "chat"
    repo.mkdir()
    resolved = resolve_mission_chat_workdir(repo_scope=str(repo), chat_folder_path=str(folder))
    assert resolved.source == WORKDIR_SOURCE_PERSONA_REPO_SCOPE
    assert not folder.exists()


def test_a_turn_with_no_grounding_runs_in_its_chat_folder(tmp_path, monkeypatch):
    from agent_runtime.turn_context.mission_chat_turn_resolvers import _default_mission_chat_workdir
    from agent_runtime.chat_turn import WORKDIR_SOURCE_CHAT_FOLDER
    from tests.agent_runtime.test_mission_chat_turn_context import _build, _resolvers

    monkeypatch.setenv("HERMES_AGENT_RUNTIME_ROOT", str(tmp_path / "runtime"))
    context = _build(resolvers=_resolvers(mission_chat_workdir=_default_mission_chat_workdir))
    assert context.workdir.source == WORKDIR_SOURCE_CHAT_FOLDER
    assert Path(context.workdir.path) == chat_folder("chat-root-1").resolve()
