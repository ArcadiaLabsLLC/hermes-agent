"""Canonical persona/instance comparisons preserve delivery ownership guards."""

from __future__ import annotations
from agent_runtime.chat_binding import create_operator_chat



import pytest

from agent_runtime.agents import PersonaInstanceStore, personas_equal


pytestmark = pytest.mark.usefixtures("persisted_persona_samples")


# --------------------------------------------------------------------------- #
# F1 — the comparison authority                                               #
# --------------------------------------------------------------------------- #


def test_personas_equal_truth_table(isolate_agent_runtime_root):
    # One canonical profile ID; unrelated identities never grant access.
    assert personas_equal("profile_alice", "profile_alice") is True
    assert personas_equal("dev", "dev") is True
    # Genuinely different personas stay different in every spelling pairing.
    assert personas_equal("profile_alice", "profile_bob") is False
    assert personas_equal("dev", "qa") is False
    assert personas_equal("profile_alice", "dev") is False
    # Absence is never agreement — a guard reading "" as a match would accept
    # precisely the requests it exists to refuse.
    assert personas_equal("", "profile_alice") is False
    assert personas_equal(None, None) is False


def test_personas_equal_folds_an_instance_id_in_a_persona_slot(
    isolate_agent_runtime_root,
):
    """The launcher's fallback path spells the target ``--persona <personainst_…>``.

    That is the same one persona through its instance ID, and it is the shape
    convicted as the plausible mechanism behind the OPEN 2026-08-22
    new-chat-first-send record.
    """

    instance = create_operator_chat(
        PersonaInstanceStore(),
        persona_id="profile_alice", display_name="Alice"
    )
    assert personas_equal(instance.id, "profile_alice") is True
    assert personas_equal(instance.id, "profile_bob") is False


# --------------------------------------------------------------------------- #
# the mission-chat fence                                                      #
# --------------------------------------------------------------------------- #


def _canonical_db():
    """``_TranscriptDB`` that DECLARES it backs the full session surface.

    ``is_canonical_session_persistence`` is the predicate behind the
    ``unknown_chat_session`` / ``foreign_chat_session`` guards, and it refuses to
    let them run against a store whose silence might only mean "I cannot
    answer". Without the marker every fence in this file is skipped and every
    assertion below passes VACUOUSLY — so the double declares it under its own
    name, which is exactly the seam the predicate exists to offer.
    """

    from tests.agent_runtime.persona_assignments_helpers import _TranscriptDB

    db = _TranscriptDB()
    db.__hermes_canonical_session_persistence__ = True
    return db


def test_the_double_actually_reaches_the_guards(isolate_agent_runtime_root):
    """Anti-vacuity: if this fails, every fence assertion below proves nothing."""

    from agent_runtime.chats import is_canonical_session_persistence

    assert is_canonical_session_persistence(_canonical_db()) is True


# --------------------------------------------------------------------------- #
# F2 — the sibling guards                                                     #
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# a retired owner's chat stays deletable                                      #
# --------------------------------------------------------------------------- #
