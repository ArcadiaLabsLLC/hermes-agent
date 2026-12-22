"""The serve's suggestion setting: read, written, and pushed to the clients that watch it.

The suggestion itself is the session owner's (``chat_turn.engine.owner_suggestions``), which reads this setting.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import Condition
from uuid import uuid4

from agent_runtime.console.drafts.notifications import SuggestionNotifications
from agent_runtime.console.drafts.settings import SuggestionRefused, SuggestionSettings, suggestion_home
from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal

__layer__ = "lanes"
SETTINGS_PREFIX = "runtime.console_suggestions.settings"


@dataclass
class Subscription:
    id: str
    context: object
    seq: int = 0


class ConsoleSuggestions:
    def __init__(self, home: Path, *, install_id):
        self.home = Path(home)
        #: Reads this installation's id (the serve hands it in); a call naming another install is refused.
        self.install_id = install_id
        self.settings = SuggestionSettings(self.home)
        self.boot = uuid4().hex
        self.condition = Condition()
        self.subscriptions: dict[str, Subscription] = {}
        self.policy: dict | None = None
        self.closed = False
        self.notifications = SuggestionNotifications(self._deliver)

    def call(self, operation, caller, params):
        """One ``settings.*`` call of *caller* (its connection context): checked against this installation and
        answered in the suggestion home's scope."""
        with suggestion_home(self.home):
            if operation != "unsubscribe" and params.get("install_id") != self.install_id():
                raise SuggestionRefused("installation_changed")
            result = _OPERATIONS[operation](self, caller, params)
        return {**result, **({"install_id": params["install_id"]} if "install_id" in params else {})}

    def settings_read(self):
        with self.condition:
            current = self.settings.read()
            current["policy_epoch"] = self.boot + ":" + current["settings_revision"]
            changed = self.policy is not None and self.policy != current
            self.policy = current
            if changed:
                for sub in self.subscriptions.values():
                    self.notifications.put(sub, SETTINGS_PREFIX + ".changed", current)
            return current

    def settings_write(self, params):
        self.settings.write(params)
        return self.settings_read()

    def subscribe(self, context):
        if context.emit is None:
            raise SuggestionRefused("push_unavailable")
        policy = self.settings_read()
        with self.condition:
            same = next((sub for sub in self.subscriptions.values()
                         if sub.context.connection_key == context.connection_key), None)
            if same is None:
                if len(self.subscriptions) >= 64:
                    raise SuggestionRefused("subscription_limit")
                same = Subscription(uuid4().hex, context)
                self.subscriptions[same.id] = same
            return {**policy, "subscription_id": same.id, "seq": 0}

    def unsubscribe(self, context, subscription_id):
        with self.condition:
            sub = self.subscriptions.get(subscription_id)
            if sub is not None and sub.context.connection_key != context.connection_key:
                raise SuggestionRefused("foreign_subscription")
            self.subscriptions.pop(subscription_id, None)
        return {"contract": 1, "released": sub is not None}

    def release(self, connection):
        with self.condition:
            self.subscriptions = {key: sub for key, sub in self.subscriptions.items()
                                  if sub.context.connection_key != connection}

    def _deliver(self, sub, method, payload):
        # The subscribe call's own serve authority, asked again live at each delivery (Allow access off releases).
        if authority_refusal(getattr(sub.context, "authority", None), method=SETTINGS_PREFIX + ".subscribe",
                             tier=TIER_CONSOLE) is not None:
            self.release(sub.context.connection_key)
            return
        with self.condition:
            if self.closed or payload["policy_epoch"] != self.policy["policy_epoch"] or sub.id not in self.subscriptions:
                return
            sub.seq += 1
            frame = {**payload, "subscription_id": sub.id, "seq": sub.seq}
        try:
            sub.context.push(method, frame)
        except Exception:  # health: allow BLE001 -- arbitrary connection sink; release observer without leaking payloads
            self.release(sub.context.connection_key)

    def close(self):
        self.notifications.close()
        with self.condition:
            self.closed = True
            self.subscriptions.clear()


_OPERATIONS = {
    "get": lambda service, caller, params: service.settings_read(),
    "set": lambda service, caller, params: service.settings_write(params),
    "subscribe": lambda service, caller, params: service.subscribe(caller),
    "unsubscribe": lambda service, caller, params: service.unsubscribe(caller, params.get("subscription_id")),
}

#: The calls the serve registers under :data:`SETTINGS_PREFIX`.
OPERATIONS = tuple(_OPERATIONS)
