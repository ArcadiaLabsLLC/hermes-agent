"""One-file-per-chat-session coverage for the mission-chat turn store.

The hardening + perf suites already lock down the transition table, stale
repair, write-ahead outcomes, the cross-process lock, and retention. This suite
covers the storage-model split itself:

- filename scheme (deterministic, filesystem-safe, collision-free);
- per-session write isolation (a write touches ONLY that session's file);
- directory-enumeration reader parity with the old whole-store read;
- session-file eviction to the archive (running / protected survive).
"""

from __future__ import annotations



from agent_runtime.chat_turn.engine.mission_chat_turns import storage as turn_storage


# ---------------------------------------------------------------------------
# Filename scheme
# ---------------------------------------------------------------------------


def test_session_filename_is_deterministic():
    stem = turn_storage._session_filename_stem("session-alpha")
    assert stem == turn_storage._session_filename_stem("session-alpha")


def test_session_filename_is_filesystem_safe():
    stem = turn_storage._session_filename_stem("a/b\\c:d*e?f|g")
    assert all(ch.isalnum() or ch in "_.-" for ch in stem)


def test_session_filename_is_collision_free_for_same_sanitized_prefix():
    # Two distinct keys that sanitize to the SAME human-readable prefix must
    # still land in different files — the sha256 suffix disambiguates.
    a = turn_storage._session_filename_stem("weird/key::with*chars")
    b = turn_storage._session_filename_stem("weird_key__with_chars")
    assert a.rsplit("_", 1)[0] == b.rsplit("_", 1)[0]  # same sanitized prefix
    assert a != b  # different hash suffix
    assert len(a.rsplit("_", 1)[1]) == turn_storage._SESSION_KEY_HASH_LEN


def test_session_filename_is_length_bounded_for_long_keys():
    stem = turn_storage._session_filename_stem("x" * 500)
    assert len(stem) <= (
        turn_storage._SESSION_KEY_PREFIX_MAX + 1 + turn_storage._SESSION_KEY_HASH_LEN
    )


def test_all_special_char_key_still_yields_a_usable_stem():
    stem = turn_storage._session_filename_stem("////")
    assert stem.startswith("session_")


# ---------------------------------------------------------------------------
# Per-session isolation
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Directory-enumeration reader parity
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# serve read-cache fingerprint (the split's one out-of-store dependency)
