"""Approval cards on an install that chats on the session owner: what an agent there waits for, on the platform.

The same cards, presses and people as :class:`.approvals.ApprovalCards`; only where an approval is read and answered
differs. The owner is asked which of its chats wait (a local question that never starts one), a waiting bound chat's
prompts are read, and a press is answered there under the approval's own id. A press on a card from before this serve
started still answers: its chat's binding says whose approval it is.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.messaging.platforms.approvals import ApprovalCards, Card
from agent_runtime.messaging.platforms.transport import CallbackPress, MessageRef

__layer__ = "lanes"
__all__ = ["OwnerApprovalCards"]

logger = logging.getLogger(__name__)


def _waiting_chats() -> set[str] | None:
    """The chats of the owner that wait for a person; None when it does not say."""
    from agent_runtime.store import owner_work

    work = owner_work()
    return {chat.session_id for chat in work.chats if chat.waiting} if work.answered else None


class OwnerApprovalCards(ApprovalCards):
    """``home_of(instance id)`` is the agent's profile home; ``client`` the serve's ``AuthorityClient``."""

    def __init__(self, transport: Any, *, client: Any, home_of: Callable[[str], Path | None],
                 waiting: Callable[[], set[str] | None] = _waiting_chats, **kwargs: Any) -> None:
        super().__init__(transport, **kwargs)
        self._client, self._home_of, self._waiting = client, home_of, waiting

    def refresh(self) -> set[str]:
        """The roots the bindings reach now; nothing is registered, :meth:`look` reads the owner."""
        roots = self._bound_roots()
        with self._lock:
            self._roots = roots
        return set(roots)

    def look(self) -> None:
        """One card per approval a bound chat waits on, and each ended one's card says so. Never raises."""
        waiting = self._waiting()
        if waiting is None:
            return
        with self._lock:
            roots = {root: instance for root, (instance, _chats) in self._roots.items()}
            cards = dict(self._cards)
        for root in {root for root in roots if root in waiting} | {card.root for card in cards.values()}:
            try:
                home = self._home_of(roots.get(root) or next(c.instance_id for c in cards.values() if c.root == root))
                pending = {} if home is None or root not in waiting else {
                    prompt["prompt_id"]: prompt for prompt in self._client.prompts(home, root) if prompt["kind"] == "approval"}
            except Exception:
                logger.warning("the approvals of chat %s cannot be read", root, exc_info=True)
                continue
            for approval_id, prompt in pending.items():
                if approval_id not in cards:
                    self._show(root, approval_id, prompt)
            for approval_id, card in cards.items():
                if card.root == root and approval_id not in pending:
                    self._ended(approval_id, "timeout" if time.monotonic() - card.shown_at >= _wait_seconds() else "resolved")

    def _follow(self, _root: str, _approval_id: str) -> None:
        """Nothing to register: :meth:`look` sees the wait end."""

    def _card_of(self, approval_id: str, press: CallbackPress) -> Card | None:
        card = super()._card_of(approval_id, press)
        if card is not None:
            return card
        with self._lock:
            bound = [(root, agent) for root, (agent, chats) in self._roots.items()
                     if any(chat == press.chat_id for chat, _thread in chats)]
        for root, agent in bound:
            home = self._home_of(agent)
            if home is not None and any(prompt["prompt_id"] == approval_id for prompt in self._client.prompts(home, root)):
                return Card(root, agent, refs=[MessageRef(press.chat_id, press.message_id)])
        return None

    def _answer(self, card: Card, approval_id: str, choice: str) -> str | None:
        """None once answered, else why not."""
        home = self._home_of(card.instance_id)
        if home is None or not self._client.answer_approval(home, card.root, approval_id, choice):
            return "approval_expired"
        return None


def _wait_seconds() -> float:
    from gateway.platforms.base_exec_approval import approval_timeout_seconds

    return float(approval_timeout_seconds())
