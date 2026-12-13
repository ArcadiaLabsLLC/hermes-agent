"""The persona session DB scope the frame's builds read through. (An agent's tool detail,
``persona_instance_detail_for_id``, lives in ``persona_assignments/detail.py``; one agent's
``prompt_observability`` section in ``prompt_observability/agent_section.py``.)
"""

from __future__ import annotations

from contextlib import contextmanager

from agent_runtime.snapshot.context import logger

__layer__ = "lanes"

__all__ = [
    "_default_persona_session_db",
    "persona_session_db_scope",
]


# STAGE 6 (duplicate-implementation retirement, 2026-08-22). Three names stood
# here and went together, because they were one lane:
#
# * ``write_snapshot(snapshot)`` — the ``snapshot.json`` boot-cache writer, which
#   also carried a ``read_model_enabled()``-gated ``ReadModel().apply_full_rebuild``
#   call. It had exactly ONE production caller in the repo,
#   ``read_model.resolve_snapshot_frame``, reached only from the ``harness
#   snapshot`` CLI verb; the serve path bypassed it by design and said so.
# * ``_sweep_stale_snapshot_tmp_files`` — swept ``.snapshot_*.tmp`` staging files
#   left by ``atomic_json_write``. It ran ONLY at a boot-cache write, so with the
#   writer gone it has neither a caller nor anything to sweep: nothing stages a
#   ``.snapshot_*.tmp`` in the store root any more.
# * ``_STALE_SNAPSHOT_TMP_AGE_SECONDS`` — that sweep's age gate.
#
# What made this a delete rather than a rewire: the CONSUMER had already left.
# The launcher's cold-paint lane read ``snapshot.json`` until MC-7 / P11 retired
# it (``mission_control_snapshot.dart:187`` records the retirement; a grep of the
# launcher's ``lib/`` finds no reader), so the boot cache served no boot. The
# live serve lane persists its cores somewhere else entirely — under
# ``<store_root>/serve_read_model/`` through ``core_cache.write_back()`` — with a
# stat fingerprint for validity rather than a stored watermark.
#
# ``paths.snapshot_path()`` SURVIVES this cut deliberately: it is the one
# authority for where that file would live, it is what an operator or a migration
# needs in order to find and remove a stale copy left by an older build, and it
# is pinned by ``tests/agent_runtime/test_paths.py``.


def _default_persona_session_db():
    # Same acquisition as the projection lane it feeds — see
    # ``chat_session_scope`` for the resolution ladder. The READ door: an
    # existing store is attached read-only, because a writer open here ran
    # upstream's data migration inside the build, moving the ``state.db`` the
    # stream watchdog fingerprints (``open_chat_session_db``'s docstring).
    # The PROCESS head only: the history summary it feeds opens each
    # ``per_profile`` head beside it (``per_profile_read_heads``, plan §2.4).
    from agent_runtime.chats import open_chat_session_db

    from agent_runtime.chats import SessionDbAccess

    return open_chat_session_db(access=SessionDbAccess.READ)


@contextmanager
def persona_session_db_scope():
    """Acquire the projection's chat ``SessionDB`` and CLOSE it on the way out.

    MCF-27: every led build used to bind ``_default_persona_session_db()`` into a
    local and drop it, so a serve accumulated one live SQLite connection per
    build for its whole life. That was not merely untidy — it is why the chat
    ``-wal`` was present mid-session at all, and therefore why "which build in
    this process wrote the sidecar last" decided whether the NEXT boot's core
    cache could hit (MCF-15). Two call sites shared the acquisition
    (``_build_snapshot_uncoalesced`` and ``status.build_status``), so ownership
    became a scope rather than a close bolted onto each of them.

    ``open_chat_session_db`` answers **None by contract** when the database is
    unavailable, and every consumer of this handle types it ``Any | None``. So the
    None arm is explicit here: ``contextlib.closing`` over a bare ``None`` raises
    ``TypeError`` at exit and would turn an unavailable chat store — an ordinary,
    already-handled state — into a failed build.

    **Why closing here cannot poison the key the build is about to be stored
    under.** ``build_snapshot`` stats the input fingerprint BEFORE it calls the
    builder (``core_cache.write_back``'s docstring owns that direction argument),
    so the key is already captured when this scope exits. And the close is
    key-NEUTRAL only because MC-3b's ``core_cache._wal_without_frames_is_content_free``
    landed: ``SessionDB.close`` drains the token queue and attempts a TRUNCATE
    checkpoint, and SQLite unlinks the WAL when the last connection goes — so an
    absent WAL and a frameless present one must key identically, which is exactly
    what that collapse guarantees. Reverting it would make this close mint a miss.
    """

    session_db = _default_persona_session_db()
    try:
        yield session_db
    finally:
        if session_db is not None:
            try:
                session_db.close()
            except Exception:  # a build must not fail on release
                logger.debug("closing the projection chat SessionDB failed", exc_info=True)
