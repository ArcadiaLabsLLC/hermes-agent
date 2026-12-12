"""Equality fences for constants that are deliberately spelled in two places.

Some constants in this repo are re-spelled rather than single-homed, on purpose:
importing across the seam would invert a dependency or drag a heavy module into
a process that wants none of it. The repo's ruling on that shape is not "never
duplicate" — it is ``agent_create.py:523-533``'s precedent: **re-spell, then
fence**. ``tests/agent_runtime/test_agent_create_service.py`` pins the four
``ERR_*`` codes against ``serve_rpc``'s same-named ones, so a one-sided edit
goes red instead of silently forking a wire contract.

This module extends that precedent to the two mirror pairs that had the comment
but not the gate. A comment is not a gate: it does not fail. Each assertion below
names BOTH files, because the thing a red here has to tell you is which of the
two spellings someone moved.

Anti-vacuity note: these tests import the real modules and compare the real
attributes. There is no fixture, no monkeypatch and no seam to mock — a
mutation of either constant is the only way to make one fail, which is exactly
the mutation the fence exists to catch.
"""

from __future__ import annotations


def test_the_mission_chat_lane_token_is_one_spelling_in_two_files():
    """``"mission_chat"`` is a wire token: it rides admission decisions out of
    ``mcp_admission`` and it is the lane ``terminal_envelope`` governs. The two
    modules do not import each other (neither is on the other's import path), so
    only this fence stands between them and two different lanes wearing one name.
    """

    import agent_runtime.mcp.admission as mcp_admission
    from agent_runtime.chat_tools import terminal_envelope

    assert mcp_admission.LANE_MISSION_CHAT == terminal_envelope.LANE_MISSION_CHAT, (
        "LANE_MISSION_CHAT has drifted: agent_runtime/mcp/admission/ and "
        "agent_runtime/chat_tools/terminal_envelope.py must spell the mission-chat lane "
        "token identically. Admission stamps one value onto its decisions and "
        "the terminal slice gates on the other, so a one-sided edit here means "
        "a persona turn is admitted to a lane nothing governs."
    )


def test_the_dispatch_reply_bound_is_one_number_in_two_files():
    """The reply-truncation bound is spelled twice along one path: the store
    bounds the persisted row (``dispatch_store``), and the delivery lane bounds
    the text it carries into the forged turn (``dispatch_delivery``). Two bounds
    that disagree do not raise — they truncate an answer twice, at two different
    characters. (The relay tool's own bound went when agent requests stopped
    waiting for a reply, RT-FU-THE-TRACE-FIELDS-FOR-A-REPLY-INSIDE-THE-SEND-RESULT-ARE-DELETED.)
    """

    from agent_runtime.running_work import dispatch_delivery
    from agent_runtime.running_work import dispatch_store

    assert dispatch_delivery.REPLY_LIMIT == dispatch_store.REPLY_LIMIT, (
        "REPLY_LIMIT has drifted: agent_runtime/running_work/dispatch/dispatch_delivery.py and "
        "agent_runtime/running_work/dispatch/dispatch_store.py must bound the reply at the same "
        "number. dispatch_store.py's own comment declares the mirror; this is "
        "the gate that comment cannot be."
    )
