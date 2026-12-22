"""Task-scoped dispatch threads on the agent-to-agent relay (agent_chat_send → mission-chat).

Split out of ``test_relay_session_lifecycle.py`` (FH-PREPUSH-TOUCHED-RELAY-LIFECYCLE-OVER-BUDGET): that
file alone took 64 s of the prepush touched step's 60 s budget, so its V3 half — the dispatch
handler lane, fresh-per-dispatch threads, lineage, replays and the clarify round trip — lives here
and runs in its own process beside the session-lifecycle half. The chokepoint guarantees they share
are stated in that file's docstring.
"""

from __future__ import annotations




# The same autouse persona seed the lifecycle half runs under.

# --------------------------------------------------------------------------- #
# Task-scoped dispatch sessions (2026-07-27)                                  #
#                                                                             #
# The 2026-07-18 fix above made an omitted-session relay CONTINUE the target's #
# default thread. Correct for a conversation, wrong for a dispatch: a mission  #
# lead briefing one teammate on ten unrelated tasks piled all ten into one     #
# thread that was re-fed to the provider every turn (observed: 293K input      #
# tokens for a 1.7K-output task). A dispatch now opens its OWN thread by       #
# default, records the thread it superseded, and reports how the thread was    #
# established — while the 2026-07-18 guarantees hold: the mint still rides the #
# canonical chokepoint, so the session is pointed, canonical, and visible.     #
# --------------------------------------------------------------------------- #




# --------------------------------------------------------------------------- #
# A paired machine answers its own agent's question by token                   #
# (RT-FU-A-CLARIFY-ANSWER-REACHES-AN-AGENT-ON-A-PAIRED-MACHINE, plan D6).       #
# This install is the FAR serve: a paired machine's turn asked a question here, #
# and its answer arrives on ``peer.agent_chat.execute`` with the token.         #
# Killing mutations (reds recorded in the commit body):                         #
# * ``auxiliary_result_metadata`` drops ``requested_by`` -> the own-ticket case red;#
# * ``chat_turn.peer_clarify_token`` takes any resolvable question -> the matrix's #
#   another-peer / operator / reseeded rows red;                                #
# * ``lower_peer_chat`` drops ``--clarify-token`` -> own-ticket red. #
# --------------------------------------------------------------------------- #


# ── dispatching at a retired placement ──────────────────────────────────────


# --------------------------------------------------------------------------- #
# The removed operator route: task-bound instance chat roots (2026-07-29)     #
#                                                                             #
# Persona instances carry a lifecycle. The chat-mode on-level instances       #
# (`personainst_<role>_agent_<hash>`) are the operator's chat targets; the    #
# bare task-bound rows (`personainst_qa_agent_1`, `personainst_goal_*`, …) belong to  #
# the goal graph and its daemon. Messaging a task-bound row's chat root       #
# WORKED mechanically — which is what made it worth removing, because the     #
# Mission Control console then misattributed the thread and the operator's    #
# chat rode a broken mission path with nothing to read. Operator ruling:      #
# remove the route, typed, with the redirect named.                           #
#                                                                             #
# The exemption is the whole design. The daemon/graph/worker lanes, root-node #
# engine turns and every agent-relay hop legitimately speak to these          #
# instances, so the guard fires ONLY on the bare operator send — no relay     #
# envelope, no --task/--goal.                                                 #
# --------------------------------------------------------------------------- #


def test_legacy_root_guard_helpers_are_removed(
    isolate_agent_runtime_root,
):
    """No hidden compatibility helper can restore the removed route split."""

    from hermes_cli.harness_parts import parser as harness_tree

    names = ["_" + "task_bound" + "_chat_root_refusal", "_mission_chat_" + "carries_mission_context"]
    assert all(not hasattr(harness_tree, name) for name in names)


def test_no_incoming_envelope_exemption_helper_remains(
    isolate_agent_runtime_root,
):
    """Chat routing no longer branches on mission-shaped envelope metadata."""
    from hermes_cli.harness_parts import parser as harness_tree

    assert not hasattr(harness_tree, "_mission_chat_" + "carries_mission_context")
