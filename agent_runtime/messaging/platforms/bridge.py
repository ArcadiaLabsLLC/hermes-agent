"""``MessagingBridge`` — a platform message becomes a turn of a persona instance (p10-messaging §3 M3).

Plan ``docs/agent-runtime-harness/planned/p10-messaging-2026-10-19.md`` §2.3. The bridge owns no session:

* **inbound** (:meth:`MessagingBridge.inbound`, the transport's ``on_update``): an update from a platform
  user with no operator row is dropped with ONE ``messaging.refused`` receipt and no reply (fail closed);
  ``/persona <name>`` writes the chat's binding through the M1 service function (``bindings.bind_chat``); an
  unbound chat is answered with the roster; a bound chat's text goes to ``owner_turns.OwnerTurns``, which sends it to
  the agent's home chat once and brings the reply back.
* **presses** go to the approval cards (``approvals.ApprovalCards``, M4) when the bridge has them, and are
  otherwise answered and dropped; the cards' watched roots are refreshed at start, after a bind and on
  every inbound message, and on every serve-lane tick (a root the launcher moved is picked up within one tick).

Receipts (``work_store.receipts.emit``): ``messaging.inbound | queued | replied | refused | bound`` — ids
and reasons only, never message text. Pinned by ``tests/agent_runtime/messaging/test_bridge_inbound.py``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from agent_runtime.observability import emit
from agent_runtime.messaging.platforms.approvals import ApprovalCards
from agent_runtime.messaging.platforms.bindings import BindingStore, bind_chat
from agent_runtime.messaging.platforms.models import MessagingRefused, Platform, Reason
from agent_runtime.messaging.platforms.operators import OperatorStore
from agent_runtime.messaging.platforms.refused import RefusedSenders
from agent_runtime.messaging.platforms.transport import CallbackPress, InboundMessage, Transport, Update

__layer__ = "lanes"
__all__ = ["PERSONA_COMMAND", "MessagingBridge"]

logger = logging.getLogger(__name__)

PERSONA_COMMAND = "/persona"




_ROSTER_MAX = 30


def _instances() -> list[Any]:
    from agent_runtime.agents import PersonaInstanceStore, instance_runs_here

    return [i for i in PersonaInstanceStore().list_all() if instance_runs_here(getattr(i, "runtime_root", ""))]


class MessagingBridge:
    """One platform's inbound → turn → reply loop over one :class:`Transport`; ``turns`` is its ``OwnerTurns``."""

    def __init__(self, transport: Transport, turns: Any, *, platform: Platform = Platform.TELEGRAM,
                 bindings: BindingStore | None = None, operators: OperatorStore | None = None,
                 roster: Callable[[], list[Any]] = _instances, approvals: ApprovalCards | None = None) -> None:
        self.transport = transport
        self.turns = turns
        self.platform = platform
        self.bindings = bindings or BindingStore()
        self.operators = operators or OperatorStore()
        self._roster = roster
        #: The approval cards' press handler (M4); None answers and drops a press.
        self.on_press: Callable[[CallbackPress], None] | None = None
        #: Told after a platform-side ``/persona`` wrote a binding (M4 re-registers its notifiers).
        self.on_bind: list[Callable[[], None]] = []
        self.approvals = approvals
        if approvals is not None:
            self.on_press = approvals.on_callback
            self.on_bind.append(approvals.refresh)

    # ── lifecycle (the serve lane, M5, calls these) ──

    def start(self, on_update: Callable[[Update], None] | None = None) -> None:
        """Watch the bound roots, start polling. ``on_update`` replaces
        :meth:`inbound` as the transport's callback (the serve lane wraps it in its home and its drain gate)."""
        if self.approvals is not None:
            self.approvals.refresh()
        self.transport.start(on_update or self.inbound)
        self.turns.start()

    def stop(self) -> None:
        self.turns.stop()
        self.transport.stop()

    # ── inbound ──

    def inbound(self, update: Update) -> None:
        """The transport's ``on_update``: one message or one button press. Never raises into the poller."""

        try:
            if isinstance(update, CallbackPress):
                self._press(update)
            elif isinstance(update, InboundMessage):
                self._message(update)
        except Exception:
            logger.warning("messaging update %s failed", getattr(update, "update_id", "?"), exc_info=True)

    def _refuse(self, update: Update, reason: Reason | str) -> None:
        emit("messaging.refused", platform=self.platform.value, update_id=update.update_id,
             chat_id=update.chat_id, user_id=update.user_id, reason=str(getattr(reason, "value", reason)))
        if reason == Reason.UNKNOWN_OPERATOR:
            # The console's "Allow" list (``runtime.messaging.refused.recent``): strangers only.
            RefusedSenders().record(self.platform, user_id=update.user_id, display=update.user_display,
                                    chat_id=update.chat_id)

    def _press(self, press: CallbackPress) -> None:
        if self.on_press is not None:
            self.on_press(press)
            return
        self.transport.answer_callback(press.callback_id, "")

    def _message(self, msg: InboundMessage) -> None:
        emit("messaging.inbound", platform=self.platform.value, update_id=msg.update_id, chat_id=msg.chat_id,
             thread_id=msg.thread_id, user_id=msg.user_id, message_id=msg.message_id)
        if not self.operators.is_allowed(self.platform, msg.user_id):
            self._refuse(msg, Reason.UNKNOWN_OPERATOR)
            return
        if self.approvals is not None:
            self.approvals.refresh()
        command, _sep, rest = msg.text.strip().partition(" ")
        if command.split("@", 1)[0].lower() == PERSONA_COMMAND:
            self.persona_command(msg, rest.strip())
            return
        binding = self.bindings.get(self.platform, msg.chat_id, msg.thread_id)
        if binding is None:
            self.roster_reply(msg)
            return
        if not self.turns.take(msg, binding.persona_instance_id):
            emit("messaging.queued", platform=self.platform.value, update_id=msg.update_id, run_id=None,
                 persona_instance_id=binding.persona_instance_id, position=0, replay=True)

    def roster_reply(self, msg: InboundMessage, lead: str = "This chat is not bound to a persona yet.") -> None:
        names = [f"- {getattr(i, 'display_name', '') or i.persona_id} ({i.id})" for i in self._roster()]
        body = "\n".join(names[:_ROSTER_MAX]) if names else "(no persona instance on this runtime)"
        self.transport.send(msg.chat_id, f"{lead}\nSend {PERSONA_COMMAND} <name> with one of:\n{body}",
                            msg.thread_id, msg.message_id)

    def persona_command(self, msg: InboundMessage, name: str) -> None:
        """``/persona <name>``: bind this chat (and thread) to the one instance the name picks."""

        wanted = name.strip().lower()
        picked = [i for i in self._roster() if wanted and wanted in {
            str(getattr(i, "display_name", "") or "").lower(), str(i.id).lower(), str(i.persona_id).lower()}]
        if len(picked) != 1:
            if wanted:
                self._refuse(msg, Reason.UNKNOWN_PERSONA)
            self.roster_reply(msg, f"No single persona is named {name!r}." if wanted else "Name a persona.")
            return
        instance = picked[0]
        try:
            bind_chat({"platform": self.platform.value, "chat_id": msg.chat_id,
                       "thread_id": msg.thread_id, "persona_instance_id": instance.id},
                      by=f"messaging:{self.platform.value}:{msg.user_id}", emit=emit)
        except MessagingRefused as refused:
            self._refuse(msg, refused.reason)
            self.roster_reply(msg, "That persona could not be bound.")
            return
        emit("messaging.bound", platform=self.platform.value, chat_id=msg.chat_id, thread_id=msg.thread_id,
             persona_instance_id=instance.id, user_id=msg.user_id)
        for listener in list(self.on_bind):
            listener()
        label = getattr(instance, "display_name", "") or instance.persona_id
        self.transport.send(msg.chat_id, f"This chat now talks to {label}.", msg.thread_id, msg.message_id)
