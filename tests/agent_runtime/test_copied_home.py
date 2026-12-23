"""A copied Hermes home works on its own chats and leaves the home it was copied from as it is."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pytest

from agent_runtime import rpc_methods  # noqa: F401 - registers the methods

pytestmark = pytest.mark.timeout(30)
SEAT = "personainst_neko_agent_1"
#: One chat in the agent's own profile, one an older engine left in the chat head.
OWN, OLD = (f"persona_chat_{SEAT}_0123456789{end}" for end in ("aa", "bb"))


def _chats(root: Path) -> dict[str, dict[str, bool]]:
    """Each profile's chats under *root*, and whether each is archived."""
    from persistence_assembly import open_persistence_reader

    answer = {}
    for name in ("base", "neko"):
        with open_persistence_reader(root / "profiles" / name) as db:
            rows = {chat: db.sessions.get(chat) for chat in (OWN, OLD)}
            answer[name] = {chat: bool(row.archived) for chat, row in rows.items() if row is not None}
    return answer


def _stores(root: Path) -> dict[str, str]:
    return {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in root.rglob("state.db")}


@pytest.fixture
def copied(tmp_path, monkeypatch):
    """``(original, copy)``: a home whose agent has one chat in its own profile, which its record names, and an older one
    in the chat head; and its copy, where this process runs with ``HERMES_HOME`` alone set."""
    from agent_runtime.agents import AgentStore, PersonaInstanceStore
    from agent_runtime.chats import publish_chat_head_home
    from agent_runtime.vocabulary import CHAT_HEAD_KIND_PER_PROFILE, AgentPersona
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope
    from tests.agent_runtime.persona_instance_mint import mint_instance
    from tests.fixtures.storage_seed import seed_session

    original, copy = tmp_path / "original", tmp_path / "copy"
    head, own = original / "profiles" / "base", original / "profiles" / "neko"
    for home in (head, own):
        home.mkdir(parents=True)
        (home / "config.yaml").write_text("model: {default: m, provider: custom}\n", encoding="utf-8")
    monkeypatch.delenv("HERMES_AGENT_RUNTIME_ROOT", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(own))
    monkeypatch.setenv("HERMES_HEAD_HOME", str(head))
    AgentStore().save(AgentPersona(id="neko", display_name="Neko", role="agent", hermes_profile="neko"))
    assert mint_instance("neko").id == SEAT
    PersonaInstanceStore().patch_fields(SEAT, chat_head_home=str(own), chat_head_kind=CHAT_HEAD_KIND_PER_PROFILE)
    for home, chat in ((own, OWN), (head, OLD)):
        with open_persistence(profile_scope(home=home)) as db:
            seed_session(db, chat, "agent_runtime_persona_chat", model_config={
                "persona_id": "neko", "persona_instance_id": SEAT, "mission_chat_root_id": chat})
            db.messages.append(chat, NewMessage(role="user", content="remember the lighthouse"))
    publish_chat_head_home()
    shutil.copytree(original, copy)
    monkeypatch.delenv("HERMES_HEAD_HOME")
    monkeypatch.setenv("HERMES_HOME", str(copy / "profiles" / "neko"))
    return original, copy


def test_a_copied_home_finds_and_moves_its_own_chats(copied):
    from agent_runtime.chats import resolve_chat_session_scope
    from agent_runtime.old_chats import adopt_legacy_chats

    original, copy = copied
    before = _stores(original)
    # What the agent's record names, and what the shared pointer names, lie in the copy.
    assert resolve_chat_session_scope(session_id=OWN).head_home == copy / "profiles" / "neko"
    assert adopt_legacy_chats(copy / "profiles" / "neko")["adopted"] == [OLD]
    assert _chats(copy) == {"base": {OLD: True}, "neko": {OWN: False, OLD: False}}
    assert _stores(original) == before
    assert _chats(original) == {"base": {OLD: False}, "neko": {OWN: False}}


def test_no_chat_is_moved_out_of_another_root_even_when_it_is_named(copied, monkeypatch, caplog):
    from agent_runtime.old_chats import adopt_chat, adopt_legacy_chats

    original, copy = copied
    before, here = _stores(original), copy / "profiles" / "neko"
    monkeypatch.setenv("HERMES_HEAD_HOME", str(original / "profiles" / "base"))
    assert not adopt_chat(here, OLD)
    for _ in range(2):
        assert OLD not in adopt_legacy_chats(here)["adopted"]
    assert [record.name for record in caplog.records if "left where they are" in record.message] \
        == ["agent_runtime.old_chats.legacy_adoption"]
    assert adopt_chat(here, OWN)  # the copy's own chat is still one it can open
    assert _stores(original) == before and _chats(original) == {"base": {OLD: False}, "neko": {OWN: False}}
