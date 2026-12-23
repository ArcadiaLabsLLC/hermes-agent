"""Lens PROVENANCE: who sent a forged Episode turn, as the chat lane's ``requested_by``.

Manual ``docs/agent-runtime-harness/lens.md#episodes-and-the-exit-door``. A forged turn is a role="user"
row that no operator typed; its ``lens_episode:`` ``finish_reason`` marker, which
``relay_policy`` builds and parses, makes the row read as Lens, never as the operator.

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

