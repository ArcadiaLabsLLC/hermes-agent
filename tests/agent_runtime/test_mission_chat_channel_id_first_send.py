"""A first send that names the operator CHANNEL id opens the instance's root.

Live 2026-10-02 (launcher lane w6-chat): on a fresh seeded instance, the first
send before "new chat" carried the conversation's thread id
``profile:base::personainst_profile_base`` as its session and was refused
"unknown explicit persona chat root". A channel id is hermes's own; its tail
is the instance (no chat yet) or the session.
"""

from __future__ import annotations


import pytest

from agent_runtime.chats import split_operator_channel_id

pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("profile:base::personainst_profile_base", ("profile:base", "personainst_profile_base")),
        ("dev::persona_chat_personainst_dev_abc", ("dev", "persona_chat_personainst_dev_abc")),
        ("persona_chat_personainst_dev_abc", None),
        ("dev::", None),
        ("a::b::c", None),
        (None, None),
    ],
)
def test_split_operator_channel_id(value, expected):
    assert split_operator_channel_id(value) == expected
