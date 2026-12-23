"""A chat the session authority compressed is still the same chat to whoever reads it: its words without the text the
compressor wrote for the model, its title, its turns' facts and its one id (real authority turns)."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.agent_runtime.one_owner import persona_turns, shared_owner  # noqa: F401  (fixtures)
from tests.agent_runtime.test_adopt_chat import older  # noqa: F401 - an agent's older chats in the chat head
from tests.agent_runtime.test_authority_chat_owner import ARCHIVED, MINE, STAMP, seat  # noqa: F401
from tests.agent_runtime.test_authority_chat_verbs import _call

FACTS = "plugin.eternia-harness.turn_facts"
PAGE = "plugin.eternia-harness.chat_page"
#: Openings of what the compressor writes for the model.
MODEL_TEXT = ("CONTEXT COMPACTION", "PRIOR CONTEXT", "demoted at compaction", "Duplicate tool output")


def _ask(authority, method, **params):
    async def call():
        rpc, _ = await authority.client()
        if method == "session.mutate":
            opened = await rpc("session.resume", session_id=params["session_id"])
            params.update(request_id=uuid.uuid4().hex, expected_revision=opened["revision"])
            if params["operation"] in ("branch", "compress"):
                params["expected_generation"] = opened["execution_generation"]
        return await rpc(method, **params)

    return authority.run(call())


def _by_the_page(authority, chat):
    """The chat read from its end, three rows a page and as many as its first turn needs; the last page has no older."""
    rows, cursor = [], {}
    while cursor is not None:
        page = _ask(authority, PAGE, session_id=chat, limit=3, **cursor)
        assert page["messages"][0]["role"] == "user" or not page["next_cursor"], page["messages"][0]
        rows[:0] = page["messages"]
        cursor = page["next_cursor"] and {"cursor": page["next_cursor"]}
    assert len({row["row_id"] for row in rows}) == len(rows)
    return rows


def _shown(rows):
    """What Eternia draws, by time: no ``model_only`` row, ``display_text`` in place of the stored text."""
    rows = sorted(rows, key=lambda row: (row.get("display_metadata") or {}).get("first_at") or row["timestamp"])
    marks = [(row, row.get("display_metadata") or {}) for row in rows]
    return [(row["role"], mark.get("display_text") or row["content"], mark.get("submission_id"))
            for row, mark in marks if not mark.get("model_only")]


@pytest.mark.timeout(210)  # a real gateway start and twelve turns
def test_a_chat_compressed_twice_reads_whole_under_one_id(persona_turns, seat, monkeypatch):  # noqa: F811
    from agent_runtime.install_roots import ensure_install_identity, roots
    from agent_runtime.serve_process.gateway_view import device_result
    from agent_runtime.shared_chats.workspace_chat_export import pending_lines
    from persistence_assembly import open_persistence_reader

    authority, model, _persona = persona_turns
    monkeypatch.setenv("HERMES_HEAD_HOME", os.environ["HERMES_HOME"])
    install = ensure_install_identity(roots.store_root()).install_id
    chat = _ask(authority, "session.create", request_id=uuid.uuid4().hex, source="gui", title="Release notes",
                follow_profile_config=True)["session_id"]
    _ask(authority, STAMP, session_id=chat, persona_instance_id=seat, client_scope=MINE)
    said = []

    def talk(turns, *, full):
        for left in reversed(range(turns)):
            number = len(said) // 2
            model.script = [{"text": f"answer {number}"}]
            if full and not left:  # a tool call that leaves the model full: compressed inside the turn
                model.script.insert(0, {"tool": "terminal", "args": {"command": "true"}, "prompt_tokens": 120000})
            text = f"question {number} " + "word " * 4000
            assert authority.turn(text, session_id=chat, submission_id=f"c{number}").outcome == "completed"
            said.extend([("user", text.strip(), f"c{number}"), ("assistant", f"answer {number}", None)])

    def reads_whole(rows):
        shown = [(role, text.strip(), sent) for role, text, sent in _shown(rows) if role != "tool" and text]
        assert shown == said
        assert not any(mark in json.dumps(_shown(rows)) for mark in MODEL_TEXT)

    def listed():
        answer = _call("runtime.operator.conversation.list", client_scope=MINE, install_id=install,
                       query="n")
        assert "result" in answer, answer
        (row,) = answer["result"]["conversations"]
        assert row["session_id"] == chat
        return row["title"], row["message_count"], row["updated_at"]

    talk(5, full=True)
    assert listed()[:2] == ("Release notes", 12)
    _ask(authority, "session.mutate", session_id=chat, operation="rename", payload={"title": "New name"})
    before = datetime.now(timezone.utc).isoformat()
    talk(5, full=True)
    with open_persistence_reader(authority.home) as db:
        parts = db.lineage.lineage(chat)
        assert len(parts) == 3, "the chat was not compressed twice"
        lines, _ = pending_lines(db, chat, {})
    assert not any(mark in json.dumps(lines) for mark in MODEL_TEXT)  # what a shared workspace is given
    title, count, updated = listed()
    assert (title, count) == ("New name", 24) and updated[:19] >= before[:19]  # said, and two tool calls with results
    opened = _ask(authority, "session.resume", session_id=chat)
    reads_whole(opened["messages"])
    paged = _by_the_page(authority, chat)
    reads_whole(paged)
    # A page's row is the opened chat's, field for field, without the model's own copy of the words.
    whole = {row["row_id"]: row for row in opened["messages"]}
    assert {row["row_id"] for row in paged} == {i for i, row in whole.items()
                                                if not (row.get("display_metadata") or {}).get("model_only")}
    for row in paged:
        opened_row = whole[row["row_id"]]
        assert {key: opened_row.get(key) for key in (*row, "archived")} == {"archived": None, **row}
    assert not any("api_content" in row for row in paged)
    end = _ask(authority, PAGE, session_id=chat, limit=6)
    assert end["messages"] == paged[-6:] and end["next_cursor"]
    other = _ask(authority, "session.create", request_id=uuid.uuid4().hex, source="gui")["session_id"]
    assert "lineage" in str(_ask(authority, PAGE, session_id=other, cursor=end["next_cursor"], refused=True))
    for verb, answer in (("session.resume", opened), (PAGE, {"messages": paged})):
        device = json.dumps(device_result(verb, answer)["messages"])
        assert "answer 5" in device and not any(mark in device for mark in MODEL_TEXT)
    assert any("CONTEXT COMPACTION" in json.dumps(body["messages"]) for body in model.requests)  # the model has it
    facts = _ask(authority, FACTS, session_id=chat)["facts"]
    assert [(line["submission_id"], line["session_id"]) for line in facts] == [(f"c{n}", chat) for n in range(10)]

    branch = _ask(authority, "session.mutate", session_id=chat, operation="branch", payload={})["branched_session_id"]
    branched = _shown(_ask(authority, "session.resume", session_id=branch)["messages"])
    assert branched and not any(mark in json.dumps(branched) for mark in MODEL_TEXT)

    talk(2, full=False)
    _ask(authority, "session.mutate", session_id=chat, operation="compress", payload={})  # by hand, in place
    reads_whole(_ask(authority, "session.resume", session_id=chat)["messages"])
    _ask(authority, "session.mutate", session_id=chat, operation="archive", payload={"archived": True})
    assert [(row["session_id"], row["title"]) for row in _ask(authority, ARCHIVED, client_scope=MINE)["sessions"]] == [
        (chat, "New name")]


@pytest.mark.timeout(180)  # a real gateway start and two turns
def test_a_message_the_summary_took_in_and_the_results_it_cut_are_still_shown(persona_turns, seat):  # noqa: F811
    authority, model, _persona = persona_turns
    notes = authority.home / "notes.txt"
    notes.write_text("\n".join(f"line {number} lorem ipsum dolor" for number in range(900)), encoding="utf-8")

    chat, asked = None, ["read it all @image:/tmp/x.png", "read it all again"]
    for text in asked:
        model.script = [{"tool": "read_file", "args": {"path": str(notes), "offset": 1 + part * 100, "limit": 100},
                         "prompt_tokens": 120000 if part in (3, 6, 8) else 10} for part in range(9)]
        chat = authority.turn(text, session_id=chat, submission_id=text).session_id

    shown = _shown(_ask(authority, "session.resume", session_id=chat)["messages"])
    # MUTATION: leave absorbed_message_uids out and the first message has no submission id.
    assert [(text, sent) for role, text, sent in shown if role == "user"] == [(text, text) for text in asked]
    # MUTATION: leave ``first_at`` out and the reply before the second request is read after its first results.
    assert [role for role, text, _sent in shown if text] == ["user", *["tool"] * 9, "assistant"] * 2, shown
    firsts = [int(re.search(r"(\d+)\|", text)[1]) for role, text, _sent in shown if role == "tool"]
    assert firsts == [1 + part * 100 for part in range(9)] * 2
    # MUTATION: leave ``cut`` empty and a tool's result is replaced by the note the model reads.
    assert not any(mark in json.dumps(shown) for mark in MODEL_TEXT)


@pytest.mark.timeout(120)  # a real gateway start
def test_a_chat_compressed_before_the_switch_is_marked_when_it_moves(persona_turns, older):  # noqa: F811
    from agent.context_compressor import _SUMMARY_END_MARKER, SUMMARY_PREFIX
    from persistence.conversation.messages import NewMessage
    from persistence_assembly import open_persistence, profile_scope

    authority, _model, _persona = persona_turns
    chat = older[1][0]
    with open_persistence(profile_scope(home=Path(os.environ["HERMES_HOME"]))) as head:
        head.messages.append(chat, NewMessage(role="user", content=f"{SUMMARY_PREFIX}\nthe past\n\n{_SUMMARY_END_MARKER}",
                                              compressed_summary=True))
        head.messages.append(chat, NewMessage(role="assistant", content="go on then"))
    _ask(authority, "plugin.eternia-harness.chat_owner.adopt")

    shown = _shown(_ask(authority, "session.resume", session_id=chat)["messages"])
    # MUTATION: skip mark_compacted_rows in _settle_old_chat and the summary is a message of the person's.
    assert [text for _role, text, _sent in shown] == ["remember the lighthouse", "I will", "go on then"]


@pytest.mark.timeout(120)  # a real gateway start and a refused turn
def test_an_agent_with_no_model_says_so(persona_turns):  # noqa: F811
    authority, model, _persona = persona_turns
    config = authority.home / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace("  default: test-model\n", ""), encoding="utf-8")

    refused = authority.turn("hello", submission_id="mine")

    assert refused.outcome == "failed" and model.requests == []
    assert [notice["code"] for line in _ask(authority, FACTS, session_id=refused.session_id)["facts"]
            for notice in line["notices"]] == ["model_unset"]


@pytest.mark.timeout(120)  # a real gateway start, a turn and a refused one
def test_a_chat_whose_settings_do_not_read_says_so(persona_turns, seat):  # noqa: F811
    from agent_runtime.upstream_doors import session_db_execute_write
    from persistence_assembly import open_persistence, profile_scope

    authority, model, _persona = persona_turns
    chat = authority.turn("hello").session_id
    asked = len(model.requests)

    def broken(_session_id):  # the chat is open already
        with open_persistence(profile_scope(home=authority.home)) as db:
            session_db_execute_write(db, lambda conn: conn.execute(
                "UPDATE sessions SET model_config='{bad' WHERE id=?", (chat,)))

    refused = authority.turn("and now?", session_id=chat, submission_id="mine", before=broken)

    assert refused.outcome == "failed" and len(model.requests) == asked
    assert [event["payload"]["notices"][0]["code"] for event in refused.events
            if event.get("type") == "plugin.eternia-harness.turn.facts"] == ["chat_unreadable"]
    assert "Start a new chat" in str(refused.events) and "{bad" not in str(refused.events)
