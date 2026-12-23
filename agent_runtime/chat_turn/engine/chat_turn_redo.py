"""Redo a delivered reply on another model, once, without moving the chat's model (RT-CHAT-TURN-MODEL-AND-REDO).

A redo is a ``runtime.chat.message`` send that carries ``turn_model`` (``turn_provider``) and
``retry_of`` naming the chat's LATEST turn that delivered a reply (Eternia plan
``REGENERATE_WITH_ANOTHER_MODEL_2026-11-12`` decision 3). The new turn answers the same operator
message on that model for this turn alone; the redone turn's rows stay in history (its reply row
gets ``retried_as``) and are left out of the model input of the redo and of every turn after a
delivered redo, so the chat reads to the model as a straight line.
"""
from __future__ import annotations

from typing import Any, Mapping

from agent_runtime.vocabulary import safe_assignment_text

__layer__ = "policy"

def _cid(record: Mapping[str, Any]) -> str:
    return safe_assignment_text(record.get("client_message_id"), limit=240)

