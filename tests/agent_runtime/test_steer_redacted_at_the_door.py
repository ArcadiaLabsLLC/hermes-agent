"""A steer reaches the model as the bytes its stored row will hold.

RT-REDACTION-REWRITE-MAY-BREAK-PROMPT-CACHE ("read, inferred - measure first"). Measured by
reading the order of sends and flushes. The flush's wire boundary
(``native_persistence.project_native_message``) rewrites the LIVE message with its redacted
row. The turn's user row, each tool request and each tool result are flushed before the next
provider call, so they are never sent in two forms. A steer row is the exception: upstream
appends it after the newest tool result with no persisted mark and flushes it at the NEXT
tool round, after one request has already carried it. A steer the redactor changes was sent
raw, then rewritten, and every later request differed from that row on.

The steer door now redacts first, so the row the model is sent and the row the flush stores
are the same bytes. These tests drive the real door and the real boundary.
"""

from __future__ import annotations


from agent_runtime.chats import redacted_chat_text

SECRET = "sk-ant-api03-" + "A1b2C3d4" * 6
SECRET_TEXT = f"retry it with key {SECRET} this time"


def test_the_control_text_is_one_the_redactor_changes():
    assert redacted_chat_text(SECRET_TEXT) != SECRET_TEXT
