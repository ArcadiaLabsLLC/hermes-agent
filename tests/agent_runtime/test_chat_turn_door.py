"""The chat-turn door, read as its consumers read it (RT-PKG-THE-CHAT-TURN-LIVES-IN-ONE-FOLDER-BEHIND-ONE-DOOR).

Killing mutations (recorded in the landing commit):
- a private name back on the door (``"_turn_workspace": ...`` in ``_LAZY_EXPORTS``) -> the surface test reds;
- a door entry pointing at a module that does not hold the name -> the surface test reds;
- ``_perform_chat_turn`` without its replay arm -> the once-only test reds;
- ``perform_chat_turn`` without its unknown-verb guard -> the unknown-verb test reds.
"""

from __future__ import annotations


import agent_runtime.chat_turn as door


def test_the_door_serves_every_name_it_lists_and_no_private_one():
    assert not [name for name in door.__all__ if name.startswith("_")]
    assert [name for name in door.__all__ if not hasattr(door, name)] == []
