"""A real agent bound to a real, durable chat root, for the turn tests that drive one.

``home`` points the running-work modules at a per-test head home; ``_seed_chat`` opens
``INSTANCE``'s chat on ``ROOT`` with real messages.
"""

from __future__ import annotations
from agent_runtime.chat_binding import bind_chat

import pytest

import agent_runtime.running_work as running_work_door
from tests.agent_runtime.chat_seed import chat_store, stored_chat

PERSONA = "dev"
# A named placement: a bind on the bare id ``personainst_dev`` is refused (agent_not_placed).
INSTANCE = "personainst_dev_agent_1"
ROOT = f"persona_chat_{INSTANCE}_0123456789ab"


@pytest.fixture
def home(tmp_path, monkeypatch):
    head = tmp_path / "home"
    head.mkdir(parents=True, exist_ok=True)
    for module in (
        running_work_door.rows,
        running_work_door.ownership,
        running_work_door.lanes_process,
        running_work_door.lanes_chat_turn,
        running_work_door.lanes_delegation,
        running_work_door.lanes_dispatch,
        running_work_door.surface,
    ):
        if "_head_home" in vars(module):
            monkeypatch.setattr(module, "_head_home", lambda: (head, "test_home"))
    yield head


def _seed_chat(root: str = ROOT, *, messages: int = 2):
    """A real instance bound to a real, durable chat root with real messages."""

    from agent_runtime.agents import PersonaInstanceStore

    instance = bind_chat(PersonaInstanceStore(),
        persona_id=PERSONA, persona_instance_id=INSTANCE, session_id=root
    )
    db = chat_store()
    stored_chat(db, root, PERSONA, title="turn section",
                messages=[("user" if index % 2 == 0 else "assistant", f"message {index}") for index in range(messages)])
    # Closed here, not left to the collector: a SessionDB collected unclosed is released on hermes_state's reaper
    # thread, whose late WAL write moves the chat database between a reading's two stats and voids its digests.
    db.close()
    return instance
