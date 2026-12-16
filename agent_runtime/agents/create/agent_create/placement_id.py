"""The seat's placement id: minted server-side when the client sends none,
fenced as deliberate when it does, and absent for an unseated create.
"""

from __future__ import annotations

import uuid
from hashlib import sha256
from typing import Any

from agent_runtime.vocabulary import (
    PLACEMENT_ID_NOT_DISCRIMINABLE_REASON,
    looks_like_deliberate_placement,
    placement_id_not_discriminable_message,
    safe_assignment_token,
)
from agent_runtime.agents.create.agent_create.outcome import AgentCreateInvalid

__layer__ = "stores"


def mint_placement_id(persona_id: str, *, key: str | None = None) -> str:
    """A server-side placement id, shaped like the launcher's own.

    The launcher normally mints this itself (``missionMintDeliberatePlacementId``)
    and sends it, so this is the fallback for a caller that only knows "put a
    <persona> at (x, y)". The hex tail is what keeps two rapid creates of one
    persona distinct — the id is IDENTITY, and the cosmetic "(2)" suffix is a
    separate concern that stays with the client (decision D-A1).

    The ``_agent_`` marker is not decoration: it is what
    ``DELIBERATE_PLACEMENT_SUFFIX`` matches, and it was MISSING here until
    2026-08-27. This function claimed parity with the launcher mint and did not
    have it, so every server-minted placement derived an instance id the
    launcher classified as a conversational channel — the wrong-alice incident
    reached through the door that requires no operator input at all.
    """

    token = safe_assignment_token(persona_id) or "persona"
    suffix = sha256(key.encode()).hexdigest() if key is not None else uuid.uuid4().hex
    return f"{token}_agent_{suffix[:8]}"


def _sent_placement_id(raw_placement: Any) -> str:
    """The client's own placement id, if it is a token that reads as deliberate, else a refusal."""

    placement_id = safe_assignment_token(raw_placement)
    if not placement_id or raw_placement != placement_id:
        # The CLI's own refusal, kept rather than softened to a mint: a
        # client that SENT a placement id is predicting an actor key from
        # it, and quietly substituting another one strands that prediction.
        raise AgentCreateInvalid(
            "placement_id_invalid",
            "invalid params: placement_id must be a non-empty token when sent",
        )
    # Asked of the SENT id only. A minted id clears this by construction,
    # and an id that reaches the store from anywhere else is a row that
    # already exists — this fence validates operator input, it does not
    # police the id space.
    if not looks_like_deliberate_placement(placement_id):
        raise AgentCreateInvalid(
            PLACEMENT_ID_NOT_DISCRIMINABLE_REASON,
            placement_id_not_discriminable_message(placement_id),
        )
    return placement_id


def _placement_id(raw_placement: Any, persona_id: str, workspace_id: str, idempotency_key: str) -> str:
    """The seat's placement id: none unseated, minted when not sent, else the sent one if it is deliberate."""

    if not workspace_id:
        # No seat, so no placement and no instance: the unseated create makes
        # the agent's template only (``create_agent_template``), named from the
        # idempotency key, and its first New chat places it.
        return ""
    if raw_placement is None:
        return mint_placement_id(persona_id, key=f"{workspace_id}\0{idempotency_key}")
    return _sent_placement_id(raw_placement)
