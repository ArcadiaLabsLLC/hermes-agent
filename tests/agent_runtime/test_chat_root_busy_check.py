"""One check answers whether a chat is busy (RT-ONE-CHECK-FOR-WHETHER-A-CHAT-IS-BUSY).

The send runner, the messaging bridge, the busy-target wait of agent_chat_dispatch
and the delivery drain all ask "does a turn hold this chat root right now". They
ask it through ``persona_chat_continuity.lease.chat_root_lease_holder`` (and its
bool face ``chat_root_is_busy``), never through a private zero-wait probe of
their own — four such copies existed, differing only in their owner label.

Killing mutation (recorded in the row's close): ``return dict(exc.owner)`` ->
``return None`` in ``chat_root_lease_holder`` reds the held-root tests here (a
busy root reads free). A private probe written back into any module reds the
source walk.
"""

from __future__ import annotations


from agent_runtime.chats import (
    chat_root_is_busy,
    chat_root_lease_holder,
    persona_chat_root_lease,
)
from agent_runtime.chats.sessions.persona_chat_continuity.lease import _lease_paths

ROOT = "persona_chat_busy_check_root"


def test_a_free_root_is_not_busy_and_the_check_leaves_it_free(isolate_agent_runtime_root):
    assert chat_root_lease_holder(ROOT, probe_owner="t") is None
    assert chat_root_is_busy(ROOT, probe_owner="t") is False
    # The check released what it took: a turn can take the root at once.
    with persona_chat_root_lease(ROOT, owner_id="the-turn", observer_kind="cli") as owner:
        assert owner["owner_id"] == "the-turn"


def test_a_held_root_is_busy_and_names_its_holder(isolate_agent_runtime_root):
    with persona_chat_root_lease(ROOT, owner_id="the-turn", observer_kind="cli"):
        holder = chat_root_lease_holder(ROOT, probe_owner="t")
        assert holder is not None and holder["owner_id"] == "the-turn"
        assert chat_root_is_busy(ROOT, probe_owner="t") is True
    assert chat_root_is_busy(ROOT, probe_owner="t") is False


def test_a_held_root_with_no_readable_owner_is_busy_not_free(isolate_agent_runtime_root):
    with persona_chat_root_lease(ROOT, owner_id="the-turn", observer_kind="cli"):
        _lease_paths(ROOT)[1].unlink()
        assert chat_root_lease_holder(ROOT, probe_owner="t") == {}
        assert chat_root_is_busy(ROOT, probe_owner="t") is True
