"""Approval cards — an exec approval on any bound root reaches the operator on the platform (p10-messaging §3 M4).

Plan ``docs/agent-runtime-harness/planned/p10-messaging-2026-10-19.md`` §2.5. Owner RULED 2026-10-19: cards
for EVERY bound root — a platform turn, a launcher turn while the operator walked away, a scheduled fire.

* :meth:`ApprovalCards.refresh` reads which roots the bindings reach: each bound instance's CURRENT chat root. The
  bridge calls it at start, after a ``/persona`` bind, on every inbound message and on every serve-lane tick.
* :meth:`ApprovalCards.look` asks the session owner which of its chats wait for a person (a local question that never
  starts one) and reads a waiting bound chat's prompts: one card per approval and chat, in upstream's wording
  (``gateway/platforms/base_exec_approval.py``: header, the command, the reason, the deadline line) with one button per
  choice the resolver accepts, labelled by ``ea_action_labels``, ``callback_data = "ap:<approval_id>:<choice>"``. A
  card whose wait ended elsewhere says so.
* :meth:`ApprovalCards.on_callback` (a press): a user with no operator row is answered "not allowed" and dropped with a
  receipt; otherwise the owner is answered under the approval's own id, and the card is edited to who answered what, or
  to the timed-out notice. A press on a card from before this serve started still answers: its chat's binding says
  whose approval it is.

The card offers ``session_controls.APPROVAL_CHOICES`` (once, deny), in upstream's order and words. Pinned by ``tests/agent_runtime/messaging/test_approval_cards.py``.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_runtime.chat_settings import session_controls
from agent_runtime.observability import emit
from agent_runtime.messaging.platforms.bindings import BindingStore
from agent_runtime.messaging.platforms.models import Platform, Reason
from agent_runtime.messaging.platforms.operators import OperatorStore
from agent_runtime.messaging.platforms.transport import Button, CallbackPress, MessageRef, Transport

__layer__ = "lanes"
__all__ = ["CALLBACK_PREFIX", "ApprovalCards", "Card", "card_choices", "card_text"]

logger = logging.getLogger(__name__)

CALLBACK_PREFIX = "ap"


def card_choices() -> list[tuple[str, str]]:
    """``(choice, label)`` in upstream's order, for every choice the operator resolver accepts."""

    from gateway.platforms.base_exec_approval import ea_action_labels

    labels = ea_action_labels()
    return [(choice, label) for choice, label in labels.items() if choice in session_controls.APPROVAL_CHOICES]


def card_text(data: dict[str, Any]) -> str:
    from gateway.platforms.base_exec_approval import (
        approval_timeout_seconds, ea_default_reason_text, ea_header_text, ea_reason_label_text,
        format_approval_deadline_line,
    )

    reason = str(data.get("description") or "").strip() or ea_default_reason_text()
    return (f"{ea_header_text()}\n\n```\n{data.get('command') or ''}\n```\n"
            f"{ea_reason_label_text()}: {reason}\n\n{format_approval_deadline_line(approval_timeout_seconds())}")


def _timed_out_text() -> str:
    from gateway.platforms.base_exec_approval import approval_timeout_seconds, format_approval_timed_out_notice

    return format_approval_timed_out_notice(approval_timeout_seconds())


def _current_root(instance_id: str) -> str | None:
    """The instance's current chat root, or None (no such instance, or no chat yet); never mints."""

    from agent_runtime.agents import PersonaInstanceStore, resolve_default_chat_session_id_for_instance

    store = PersonaInstanceStore()
    try:
        instance = store.get(instance_id)
    except Exception:
        return None
    return resolve_default_chat_session_id_for_instance(store, persona_id=instance.persona_id,
                                                        persona_instance_id=instance.id)


@dataclass
class Card:
    root: str
    instance_id: str
    refs: list[MessageRef] = field(default_factory=list)
    done: bool = False
    shown_at: float = field(default_factory=time.monotonic)


def _waiting_chats() -> set[str] | None:
    """The chats of the session owner that wait for a person; None when it does not say."""
    from agent_runtime.store import owner_work

    work = owner_work()
    return {chat.session_id for chat in work.chats if chat.waiting} if work.answered else None


class ApprovalCards:
    """``home_of(instance id)`` is the agent's profile home; ``client`` the serve's ``AuthorityClient``."""

    def __init__(self, transport: Transport, *, client: Any, home_of: Callable[[str], Path | None],
                 platform: Platform = Platform.TELEGRAM,
                 bindings: BindingStore | None = None, operators: OperatorStore | None = None,
                 waiting: Callable[[], set[str] | None] = _waiting_chats,
                 current_root: Callable[[str], str | None] = _current_root) -> None:
        self.transport = transport
        self._current_root = current_root
        self.platform = platform
        self.bindings = bindings or BindingStore()
        self.operators = operators or OperatorStore()
        self._client, self._home_of, self._waiting = client, home_of, waiting
        self._lock = threading.Lock()
        self._roots: dict[str, tuple[str, list[tuple[str, str | None]]]] = {}  # root -> (instance, chats)
        self._cards: dict[str, Card] = {}

    # ── which roots are watched ──

    def refresh(self) -> set[str]:
        """Read the roots the bindings reach now; returns them."""

        roots = self._bound_roots()
        with self._lock:
            self._roots = roots
        return set(roots)

    def _bound_roots(self) -> dict[str, tuple[str, list[tuple[str, str | None]]]]:
        roots: dict[str, tuple[str, list[tuple[str, str | None]]]] = {}
        for binding in self.bindings.list(self.platform):
            root = self._current_root(binding.persona_instance_id)
            if root:
                roots.setdefault(root, (binding.persona_instance_id, []))[1].append((binding.chat_id, binding.thread_id))
        return roots

    # ── a pending approval ──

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
                    self._ended(approval_id, timed_out=time.monotonic() - card.shown_at >= _wait_seconds())

    def _show(self, root: str, approval_id: str, data: dict[str, Any]) -> None:
        with self._lock:
            instance_id, chats = self._roots.get(root, ("", []))
        if not approval_id or not chats:
            return
        buttons = [Button(label, f"{CALLBACK_PREFIX}:{approval_id}:{choice}") for choice, label in card_choices()]
        card = Card(root, instance_id)
        text = card_text(data)
        for chat, thread in chats:
            try:
                card.refs.append(self.transport.send_card(chat, text, buttons, thread))
            except Exception:
                logger.warning("an approval card could not be sent to a %s chat", self.platform.value, exc_info=True)
        with self._lock:
            self._cards[approval_id] = card
        emit("messaging.approval_card", platform=self.platform.value, root=root, approval_id=approval_id,
             cards=len(card.refs))

    def _ended(self, approval_id: str, *, timed_out: bool) -> None:
        """The wait ended. A card nobody answered here says how."""

        with self._lock:
            card = self._cards.pop(approval_id, None)
        if card is None or card.done:
            return
        self._edit(card, _timed_out_text() if timed_out else "Answered from another surface.")

    def _edit(self, card: Card, text: str) -> None:
        card.done = True
        for ref in card.refs:
            try:
                self.transport.edit(ref, text)
            except Exception:
                logger.warning("an approval card could not be edited", exc_info=True)

    # ── a press ──

    def on_callback(self, press: CallbackPress) -> None:
        prefix, _sep, rest = press.data.partition(":")
        approval_id, _sep, choice = rest.partition(":")
        if prefix != CALLBACK_PREFIX:
            self.transport.answer_callback(press.callback_id, "")
            return
        if not self.operators.is_allowed(self.platform, press.user_id):
            emit("messaging.refused", platform=self.platform.value, update_id=press.update_id, chat_id=press.chat_id,
                 user_id=press.user_id, reason=Reason.UNKNOWN_OPERATOR.value)
            self.transport.answer_callback(press.callback_id, "Not allowed.")
            return
        card = self._card_of(approval_id, press)
        if card is None:
            self.transport.answer_callback(press.callback_id, "This approval is no longer pending.")
            return
        card.done = True  # the look that sees this answer must not edit the card first
        if (refused := self._answer(card, approval_id, choice)) is not None:
            emit("messaging.approval_refused", platform=self.platform.value, approval_id=approval_id, reason=refused)
            card.done = False
            if refused == "approval_expired":
                self._edit(card, _timed_out_text())
            self.transport.answer_callback(press.callback_id, "Not accepted.")
            return
        labels = dict(card_choices())
        who = press.user_display or press.user_id
        self._edit(card, f"Denied by {who}." if choice == "deny" else f"Approved ({labels.get(choice, choice)}) by {who}.")
        emit("messaging.approval_answered", platform=self.platform.value, approval_id=approval_id, choice=choice,
             user_id=press.user_id)
        self.transport.answer_callback(press.callback_id, "Done.")

    def _card_of(self, approval_id: str, press: CallbackPress) -> Card | None:
        with self._lock:
            card = self._cards.get(approval_id)
            bound = [(root, agent) for root, (agent, chats) in self._roots.items()
                     if any(chat == press.chat_id for chat, _thread in chats)]
        if card is not None:
            return card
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
