"""``persona tool-diff`` prints the cost layer's split, not the callable count alone (toolvis slice 4).

Plan: ``docs/agent-runtime-harness/archive/tool-visibility-authority-split-2026-10-08.md`` §0 and
§3 slice 4, ruling R1. The headline used to read ``neko_supervisor: 45 tools`` while the turn
shipped 27; it now leads with ``eager · deferred · unavailable · blocked`` and keeps the
callable-by-name count (``final_tool_count``, which the Launcher reads) in parentheses. Driven
through the REAL argparse tree, the real chat-lane bundle and the real registry.
"""

from __future__ import annotations

import json

from tests.hermes_cli.test_persona_tool_diff_declaration import (  # fixtures
    _seed_persona,
    _tool_diff,
    bound_profile_home,
    hermetic_runtime_root,
)


def test_tool_diff_prints_the_split(bound_profile_home, capsys):
    _seed_persona()

    assert _tool_diff("dev", "--json") == 0
    payload = json.loads(capsys.readouterr().out)
    surface, visibility = payload["tool_surface"], payload["tool_visibility"]
    counts = surface["counts"]
    assert surface["contract_source"] == "chat_lane_bundle", surface.get("unavailable")
    assert counts["eager"] > 0 and counts["eager"] == visibility["eager_tool_count"]
    assert visibility["deferred_tool_count"] == counts["deferred"]
    # 35 -> 36: agent_chat gained agent_add_instance (2ae02cbf29, RT-AGENTS-HAVE-A-TOOL-TO-ADD-AN-INSTANCE).
    # 34 -> 35: harness_core names browser-use, so browser_exec is callable (d572176d5c, owner 2026-11-10).
    # 44 -> 34: upstream v0.23.1 deleted the ten browser_* action tools (68500d9ff9).
    # 41 -> 44: RT-COURSE-PERSONA-TOOLS (``0c4361389d``) added the ``course`` toolset's three tools;
    # the declaration twin followed then, this pin did not (RT-LINUX-REDS-SEVEN-TESTS).
    # 36 -> 37: ``work_row``, the agent's row tool, joined ``board`` (RT-SM-THE-WORK-ENGINE-READS-THE-ROW-AND-THE-CHAT-NOT-ITS-OWN-RUN-RECORDS).
    # 37 -> 34: the board deletion (a0418385048) and the chat live log deletion (e832052f433) took three tools.
    assert visibility["final_tool_count"] == 34, "R1: the callable-by-name count keeps its meaning"

    assert _tool_diff("dev") == 0
    out = capsys.readouterr().out
    head = (f"dev: {counts['eager']} eager · {counts['deferred']} deferred · "
            f"{counts['unavailable']} unavailable · {counts['blocked']} blocked (34 callable by name)")
    assert head in out, out
    # Each non-eager group names the rule that moved it.
    for state in ("deferred", "unavailable"):
        for reason in {row["reason"] for row in surface[state].values()}:
            assert f"{state} ({reason})" in out, (state, reason)


def test_tool_diff_computes_the_surface_once(bound_profile_home, capsys, monkeypatch):
    """Owner ruling 2026-10-09: one surface per preview. The bundle's capability account no
    longer computes a preview surface (the HUD reads the settled receipt), so a fresh bundle
    build plus ``_preview_tool_surface`` is ONE ``compute_tool_surface``, not two."""

    from agent_runtime.chat_tools import tool_surface
    from agent_runtime.chat_tools.chat_lane_bundle import invalidate_chat_lane_bundles

    _seed_persona()
    calls = []
    real = tool_surface.compute_tool_surface
    monkeypatch.setattr(tool_surface, "compute_tool_surface",
                        lambda **kw: calls.append(kw) or real(**kw))
    invalidate_chat_lane_bundles()

    assert _tool_diff("dev", "--json") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["tool_surface"]["contract_source"] == "chat_lane_bundle"
    assert len(calls) == 1, f"{len(calls)} surface computes for one preview"
