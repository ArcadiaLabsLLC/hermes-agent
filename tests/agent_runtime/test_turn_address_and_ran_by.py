"""RT-NAMING-ADDRESS-VALUE + RT-TURN-EDITION-STAMP: one typed address, and every turn record prints it
beside the edition / commit / code tree that ran it (naming map, § The address and ruling 9)."""

from __future__ import annotations

import pytest

from agent_runtime.vocabulary import address as addr

TURN = "machine:mach_ab12/namespace:acct-0123456789abcdef/persona-instance:personainst_neko/chat:20261025_x:1/turn:t_9"


@pytest.mark.parametrize("text", [
    TURN,
    "machine:mach_ab12/namespace:base",
    "realm:realm_1/realm-workspace:ws_default/repo-slot:launcher",
    "machine:mach_ab12/namespace:stagec-smoke/slot-folder:ws_default/launcher",
])
def test_print_and_parse_are_one_format(text):
    parsed = addr.parse(text)
    assert str(parsed) == text
    assert addr.parse(str(parsed)) == parsed


def test_each_segment_is_read_by_its_kind():
    parsed = addr.parse(TURN)
    assert parsed.get("chat") == "20261025_x:1"  # only the first ':' splits kind from id
    assert parsed.get(addr.Kind.TURN) == "t_9"
    assert addr.parse("machine:m/namespace:n/slot-folder:ws/slot").get("slot-folder") == "ws/slot"


@pytest.mark.parametrize("text", [
    "personainst_neko",                          # a bare id names nothing
    "chat:c/turn:t",                             # not a prefix of any chain
    "machine:m/persona-instance:p",              # a segment skipped
    "machine:m/namespace:n/repo-slot:x",         # two chains mixed
    "machine:m/namespace:n/slot-folder:ws",      # slot-folder is a pair
    "machine:/namespace:n",                      # an empty id
    "machine:m n",                               # whitespace in an id
    "edition:developer",                         # editions are never a segment (ruling 9)
    "",
])
def test_what_is_not_an_address_refuses(text):
    with pytest.raises(addr.AddressError):
        addr.parse(text)


def test_ran_by_keeps_only_its_three_shapes():
    from agent_runtime.chat_turn import safe_ran_by

    assert safe_ran_by({"edition": "bundled", "commit": "ABC", "code_tree": "0f", "x": 1}) == {
        "edition": "bundled", "commit": None, "code_tree": "0f"}
    assert safe_ran_by({"edition": "nightly"}) is None
