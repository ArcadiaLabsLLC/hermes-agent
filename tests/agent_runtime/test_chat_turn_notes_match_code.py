"""The written description of a chat turn says what the code does (RT-CHAT-TURN-NOTES-CONTRADICT-THE-CODE).

Two notes had drifted: ``persona_runtime.py`` said the Mission Control caller passes ``session_id=None``
with the transcript "baked into the message", while ``chat_turn_commit/run.py`` passes the chat's native
tip and the transcript as structured ``conversation_history``; and the canon doc's opening sentence had
two ``###`` sections spliced into the middle of it.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _text(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_the_canon_docs_opening_sentence_is_whole():
    """Killing mutation: move a ``###`` section back between "sits under" and "## Open rows" -> red."""

    doc = _text("docs/agent-runtime-harness/05-chat-turn-lane.md")
    assert "sits under `## Open rows`, `## Unverified carry-forward`, or is gone." in doc
    opening = doc.split("\n## ", 1)[0]
    assert "\n### " not in opening
    # The two sections the splice carried are still in the doc, once each.
    assert doc.count("### Durable provider-refusal transcript marker") == 1
    assert doc.count("### Known setup refusal before provider dispatch") == 1
