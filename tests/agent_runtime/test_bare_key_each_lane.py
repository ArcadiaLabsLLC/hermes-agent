"""A bare upstream-known key reaches no reader unmasked, lane by lane, through each lane's REAL path.

RT-FU-A-BARE-KEY-IN-A-STREAM-FRAME-OR-CHAT-LOG-LINE-IS-NOT-ASKED-OF-THE-ONE-SCRUBBER (review
w1118a.69: reproduce per lane first; only a lane that leaks asks the one scrubber). The keys
are FAKE: an upstream prefix shape (``hf_``, ``glpat-``) with filler, never a real credential.
"""

from __future__ import annotations

import json

import pytest

from contextlib import closing

from agent_runtime.chat_verbs import return_summary_to_parent_session
from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.upstream_doors import conversation_messages
from persistence.conversation.messages import ConversationRequest
from tests.agent_runtime.persona_samples import sample_personas
from tests.agent_runtime.persona_instance_mint import mint_hidden_copy
from agent_runtime.agents.identity.persona_assignments.steering import set_parents

FAKE_HF = "hf_" + "QaF" + "FAKE" * 4 + "0000"
FAKE_GITLAB = "glpat-" + "FAKEfake" + "x" * 12
FAKES = (FAKE_HF, FAKE_GITLAB)
PROSE = f"deployed with {FAKE_HF} then pushed using {FAKE_GITLAB} ok"


def _leaks(value) -> list[str]:
    blob = value if isinstance(value, str) else json.dumps(value, default=str)
    return [key for key in FAKES if key in blob]


def _persona(persona_id: str):
    return next(persona for persona in sample_personas() if persona.id == persona_id)


def _child_returns(summary: str, session_id: str) -> None:
    store = PersonaInstanceStore()
    parent = mint_hidden_copy(store=store, persona=_persona("neko_supervisor"))
    child = mint_hidden_copy(store=store, persona=_persona("dev"))
    child = set_parents(store, child.id, [parent.id], goal_id="task_bare_key")
    return_summary_to_parent_session(child.id, parent_session_id=session_id, summary=summary)


def test_a_child_s_returned_bare_key_is_masked_in_the_chat_history():
    _child_returns(PROSE, "bare_key_history")
    from tests._downstream.state_db_scope import open_test_store

    with closing(open_test_store()) as db:
        stored = conversation_messages(db, "bare_key_history", ConversationRequest())
    assert stored and _leaks(stored) == []


@pytest.mark.parametrize("mode", ["strict", "observe"])  # an install is set up in observe
def test_a_bare_key_in_a_chat_title_and_preview_is_masked(mode, monkeypatch):
    monkeypatch.setenv("HERMES_REDACTION_MODE", mode)
    # The roster row's title (cut at 120) and preview (cut at 180) are cut AFTER the key is
    # hidden: a key straddling the cut would otherwise leave a head too short for any rule.
    from agent_runtime.chats.sessions.persona_chat_history.history_rows import chat_history_row

    straddle = "x" * 170 + " " + FAKE_HF
    row = chat_history_row({"title": f"rotate {FAKE_GITLAB}", "preview": straddle},
                       persona_id="dev", instance_id="dev-1", session_id="bare_key_row")
    assert "«redacted:glpat-…»" in row["title"]
    assert "hf_QaF" not in json.dumps(row, default=str)
    named = chat_history_row({"title": "API_KEY=super-secret", "preview": "password: super-secret"},
                             persona_id="dev", instance_id="dev-1", session_id="named_secret_row")
    assert "super-secret" not in json.dumps(named, default=str)
