"""What a chat's owner keeps of a message once its turn is over: the words, without the secrets in them.

The chat's rows are masked as they are written. Upstream also keeps each message as it was sent in its queue table
(``session_admissions.payload_json``), for good: a queued message has to run as it was typed, but one whose turn has
ended is only ever recognised again by its digest, which stays as it was made. So its text is masked as the chat's
rows are. Upstream calls ``release_admission_media`` for every message that ended, by whatever exit, off its loop and
after the reply was shown; what an owner did not get to is masked when the next one starts.

Left as sent: a message still queued, running, unknown, or on its way into a running turn (it may be queued again);
and those upstream compares word for word after they ended, a group chat's and the HTTP API's.
"""

from __future__ import annotations

import functools
import json
import logging
from typing import Any

__layer__ = "lanes"
__all__ = ["mask_settled_inputs"]

logger = logging.getLogger(__name__)

#: ``state_meta``: every message up to this ``seq`` has ended and is masked.
_MASKED_TO = "eternia.masked_inputs.v1"
_OURS = "request_id NOT LIKE 'hosted:%' AND principal_id != 'api'"
_ENDED = "status = 'terminal' AND outcome IS NOT 'steering'"


def mask_settled_inputs() -> None:
    """Called by the eternia-harness plugin's registration, so every owner has it, a phone's too. Once a process."""
    from gateway import session_ingress_media, session_unattended_unknown

    release, recover = session_ingress_media.release_admission_media, session_unattended_unknown.settle_recovered_unattended
    if getattr(release, "masks_the_text", False):
        return

    @functools.wraps(release)
    def release_and_mask(store, admission_id):
        try:
            return release(store, admission_id)
        finally:
            # A turn may have taken several messages, and each is ended by the one write.
            _mask(store, "(target_session_id, owner_epoch, generation) = (SELECT target_session_id, owner_epoch, "
                         "generation FROM session_admissions WHERE admission_id = ?) OR admission_id = ?",
                  (admission_id, admission_id))

    @functools.wraps(recover)
    def recover_and_mask(store, epoch):
        try:
            return recover(store, epoch)
        finally:
            _mask_what_was_left(store)

    release_and_mask.masks_the_text = True
    session_ingress_media.release_admission_media = release_and_mask
    session_unattended_unknown.settle_recovered_unattended = recover_and_mask


def _mask_what_was_left(store: Any) -> None:
    """At an owner's start, before any chat runs."""
    from agent_runtime.upstream_doors import session_db_execute_write, session_db_read_all

    try:
        # Deleted text is overwritten in the file from here on: each step of a message rewrites its row.
        session_db_execute_write(store, _overwrite_what_goes)
        saved = session_db_read_all(store, "SELECT value FROM state_meta WHERE key = ?", (_MASKED_TO,))
        done = int(saved[0][0]) if saved else 0
        reach = session_db_read_all(store, f"SELECT coalesce(min(CASE WHEN {_ENDED} THEN NULL ELSE seq END) - 1, max(seq)) "
                                           "FROM session_admissions WHERE seq > ?", (done,))[0][0]
    except Exception:
        logger.warning("what ended messages kept of their text was not checked", exc_info=True)
        return
    if reach is not None and _mask(store, "seq > ?", (done,)):
        session_db_execute_write(store, lambda conn: conn.execute(
            "INSERT INTO state_meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_MASKED_TO, str(reach))))


def _overwrite_what_goes(conn: Any) -> None:
    conn.execute("PRAGMA secure_delete = ON").fetchall()


def _mask(store: Any, which: str, params: tuple) -> bool:
    """Mask the ended messages of ``which``; False when it could not. It never costs the turn, which has ended."""
    from agent_runtime.upstream_doors import session_db_execute_write, session_db_read_all

    try:
        rows = session_db_read_all(store, "SELECT admission_id, payload_json FROM session_admissions "
                                          f"WHERE ({which}) AND {_ENDED} AND {_OURS}", params)
        masked = [(text, row[0], row[1]) for row in rows if (text := _without_secrets(row[1])) != row[1]]
        if masked:
            def write(conn):
                _overwrite_what_goes(conn)
                # Read again here: a message on its way into a running turn may be back in the queue by now.
                conn.executemany("UPDATE session_admissions SET payload_json = ? WHERE admission_id = ? AND "
                                 f"payload_json = ? AND {_ENDED}", masked)

            session_db_execute_write(store, write)
        return True
    except Exception:
        logger.warning("an ended message's text was not masked", exc_info=True)
        return False


def _without_secrets(payload_json: str) -> str:
    from agent_runtime.chats.sessions.persona_chat_continuity.bounds import redacted_chat_text

    payload = json.loads(payload_json)
    if not isinstance(payload, dict):
        return payload_json
    changed = False
    for held in (payload, payload.get("cli_turn_v1"), payload.get("display_v1"),
                 (payload.get("native_text_v1") or {}).get("event")):
        for name in ("text", "api_text", "title_preview"):
            said = held.get(name) if isinstance(held, dict) else None
            if isinstance(said, str) and (text := redacted_chat_text(said)) != said:
                held[name], changed = text, True
    return json.dumps(payload) if changed else payload_json
