from __future__ import annotations
from agent_runtime.chat_binding import bind_chat

from persistence.conversation.sessions import NewSession

import json

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chats import PersonaChatBusyError, native_lineage_summary, persona_chat_root_lease, native_wire_row
from agent_runtime.tool_guards import current_tool_execution_scope, tool_execution_scope
from tests._downstream.state_db_scope import open_test_store


def _stored(message: dict) -> dict:
    """The row as the chat keeps it."""
    return native_wire_row(message).row


def test_03_multiple_roots_repoint_only_the_default(isolate_agent_runtime_root):
    store = PersonaInstanceStore()
    first = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="persona_chat_first")
    second = bind_chat(store, persona_id="dev", persona_instance_id="personainst_dev_agent_1", session_id="persona_chat_second")
    assert first.id == second.id
    assert second.default_chat_session_id == "persona_chat_second"


def test_08_same_root_lease_is_exclusive(isolate_agent_runtime_root):
    with persona_chat_root_lease("root_a"):
        with pytest.raises(PersonaChatBusyError):
            with persona_chat_root_lease("root_a"):
                pass


def test_09_different_root_leases_do_not_contend(isolate_agent_runtime_root):
    with persona_chat_root_lease("root_a"):
        with persona_chat_root_lease("root_b"):
            assert True


def test_09a_a_failed_byte_unlock_is_reported_and_release_still_works(
    isolate_agent_runtime_root, caplog
):
    """A swallowed unlock failure is the producer side of the stale-lock class.

    The release `finally` may never raise and may never skip `os.close(fd)` —
    that part is unchanged and is asserted below by re-acquiring the same root.
    What changed is that the failure is no longer a bare `pass`: without a line
    naming the root, the delivery drain's `lease_busy_ownerless` on the consumer
    side has nothing to correlate against and stays a hypothesis forever.

    THE UNLOCK STUB IS SCOPED (EG-0.1). Dropping it with ``monkeypatch.undo()``
    unwound the shared per-test instance, so the second lease below was taken
    against the OPERATOR's live runtime root — the lease file out there is the
    physical evidence. A scoped context drops the stub and only the stub.
    """

    import logging

    from agent_runtime.chats import persona_chat_continuity

    with pytest.MonkeyPatch.context() as broken_unlock:
        broken_unlock.setattr(
            persona_chat_continuity.lease,
            "unlock_fd",
            lambda fd: (_ for _ in ()).throw(OSError("unlock refused")),
        )

        with caplog.at_level(logging.WARNING, logger=persona_chat_continuity.__name__):
            with persona_chat_root_lease("root_unlock_fail"):
                pass

    warnings = [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING]
    assert any("root_unlock_fail" in message and "unlock" in message.lower() for message in warnings), warnings

    # Behaviour unchanged: the handle close still released the lock, so the
    # very next acquisition of the same root succeeds — with the real `unlock_fd`
    # back, because the context above has exited.
    with persona_chat_root_lease("root_unlock_fail"):
        assert True


def test_16_safe_message_redacts_secrets():
    assert "topsecret" not in _stored({"role": "user", "content": "api_key=topsecret"})["content"]


def test_17_safe_message_preserves_admitted_content():
    text = "  preserve indentation\n" * 1400
    assert _stored({"role": "user", "content": text})["content"] == text


def test_25_tool_scope_is_root_stable_and_restored():
    assert current_tool_execution_scope() is None
    with tool_execution_scope("root"):
        assert current_tool_execution_scope() == "root"
    assert current_tool_execution_scope() is None


def test_27_json_shaped_tool_secret_is_redacted():
    row = _stored(
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_1",
                    "function": {
                        "name": "terminal",
                        "arguments": '{"token":"topsecret","command":"ok"}',
                    },
                }
            ],
        }
    )
    arguments = row["tool_calls"][0]["function"]["arguments"]
    assert "topsecret" not in arguments
    assert json.loads(arguments) == {"token": "[redacted]", "command": "ok"}


def test_29_lineage_depth_is_compression_depth_not_turn_count(tmp_path):
    db = open_test_store(tmp_path / "state.db")
    db.sessions.create(NewSession(session_id="root", source="agent_runtime_persona_chat"))
    db.sessions.end("root", "compression")
    db.sessions.create(NewSession(session_id="tip", source="agent_runtime_persona_chat", parent_session_id="root"))
    assert native_lineage_summary(db, "root") == {
        "active_session_id": "tip",
        "continuation_depth": 1,
    }


# ── a mint for a target that can never be served writes nothing ─────────────


# ---------------------------------------------------------------------------
# The OTHER end of the early bind: the window it opens, and the retraction that
# closes it. ``open_chat`` runs before ``create_session`` on purpose (above), so
# for the instant between them the instance points at a root no transcript store
# holds — the phantom ``persona_chat_durability`` closed on the CREATE lane by
# persisting at the bind argument. This lane cannot borrow that fix: its
# ``session_db`` is the CALLER's handle and the durability helper acquires the
# process DEFAULT store, so it would write the row into a different database
# from the one this mint's reader dereferences. The bind is retracted instead.
# ---------------------------------------------------------------------------


# ── the half of the bind the retraction used to forget ──────────────────────
#
# ``open_chat`` sets ``instance.mode = "chat"`` in the same breath as it writes
# the pointer. The retraction put the pointers back and left the mode, so a
# retracted FRESH mint produced a row in ``mode == "chat"`` with no chat at all
# — the exact state ``clear_chat_session_binding`` exists to demote away from,
# reached by the one unbind path that does not go through it.
#
# That is not cosmetic. ``persona_instance_summary`` ships ``mode`` on the wire,
# the launcher decodes ``chat`` to ``MissionAgentInstanceMode.chatHistory``
# (``mission_agent_instance.dart``), and its persona-best election ranks
# ``chatHistory`` ABOVE ``configuredIdle``
# (``mission_instance_resolution.dart``'s tier table) — so a retracted mint
# out-ranks a genuinely idle sibling on the strength of a conversation that was
# never written.
