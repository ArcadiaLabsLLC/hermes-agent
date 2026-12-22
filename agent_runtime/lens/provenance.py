"""Lens PROVENANCE: who sent a forged Episode turn, as the chat lane's ``requested_by``.

Plan ``p10-agent-2026-10-19.md`` §5.2 decision 3. A forged turn is a role="user"
row that no operator typed; the mission-chat handler decodes this value (in
``chat_history_writes._resolve_relay_sender_marker``) into the ``lens_episode:``
``finish_reason`` marker that ``relay_policy`` builds and parses, so the row reads
as Lens, never as the operator. Same road as a dispatch delivery
(``relay_policy.delivery_requested_by``).

* ``requested_by`` = ``lens-episode:<episode_id>:<monitor_id>``;
* ``client_message_id`` = ``lens-episode-<episode_id>`` — the idempotency key, so a
  retried forge converges on the chat lane's existing dedup (as
  ``dispatch-delivery-<id>`` does).
"""

from __future__ import annotations


__layer__ = "models"

LENS_REQUESTED_BY = "lens-episode"


def lens_client_message_id(episode_id: str) -> str:
    return f"{LENS_REQUESTED_BY}-{str(episode_id).strip()}"

