"""Serve-owned suggestion lifecycle: bounded work, scoped push and stale-result fences.

The draft itself is upstream's next-prompt prediction on the chat's own model (``turn_captures.predict_draft``);
this service keeps the Console's settings, subscriptions, push, receipts and dismissals over it.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import logging
import sqlite3
from pathlib import Path
from threading import Condition, Thread
import time
from uuid import uuid4

from agent_runtime.vocabulary import TIER_CONSOLE, authority_refusal
from agent_runtime.chats import suggestion_context
from agent_runtime.console.drafts.turn_captures import predict_draft, watch_chats
from agent_runtime.console.drafts.settings import SuggestionRefused, SuggestionSettings, suggestion_home
from agent_runtime.console.drafts.store import SuggestionStore, attempt_key, suggestions_db
from agent_runtime.agents import OPERATOR_IDENTITY_PARAMS

from agent_runtime.console.drafts.notifications import SuggestionNotifications

__layer__ = "lanes"
logger = logging.getLogger(__name__)
SETTINGS_PREFIX = "runtime.console_suggestions.settings"
CHAT_PREFIX = "runtime.operator.conversation.suggestions"
IDENTITY_KEYS = OPERATOR_IDENTITY_PARAMS


def suggestion_failure_reason(exc):
    """Classify public exception facts, never parse or return provider text."""
    from httpx import TimeoutException

    classifiers = {
        SuggestionRefused: lambda error: error.reason,
        sqlite3.Error: lambda error: "storage",
    }
    for kind, classify in classifiers.items():
        if isinstance(exc, kind):
            return classify(exc)
    reason = {401: "auth", 403: "auth", 429: "rate_limit"}.get(getattr(exc, "status_code", None))
    if reason:
        return reason
    cause = exc
    for _ in range(4):
        if isinstance(cause, (TimeoutError, TimeoutException)):
            return "timeout"
        cause = getattr(cause, "__cause__", None)
    return "provider"


@dataclass
class Subscription:
    id: str
    context: object
    subject: dict | None
    seq: int = 0


class ConsoleSuggestions:
    def __init__(self, home: Path, *, probe, install_id, validate, context_reader=suggestion_context, generator=predict_draft, clock=time.time, observe=None):
        self.home = Path(home)
        #: Checks a subject names this install's exact operator conversation (the serve hands in the chats
        #: feature's ``validate_operator_conversation``); it raises on any other.
        self.validate = validate
        #: Reads this installation's id (the serve hands it in); a call naming another install is refused.
        self.install_id = install_id
        self.settings = SuggestionSettings(self.home)
        self.context_reader = context_reader
        self.generator = generator
        self.clock = clock
        self.boot = uuid4().hex
        self.condition = Condition()
        self.subscriptions: dict[str, Subscription] = {}
        self.pending: dict[str, tuple[dict, float, str, bool]] = {}
        self.running: set[str] = set()
        self.states: dict[str, dict] = {}
        self.last_dispatch: dict[str, float] = {}
        self.policy: dict | None = None
        self.pool = None
        self.scheduler = None
        self.closed = False
        self.store = SuggestionStore(suggestions_db(self.home), probe=probe, clock=clock)
        self.notifications = SuggestionNotifications(self._deliver)
        self.observe = observe
        self.cancel_observation = None
        watch_chats(self._watches_chat)

    def _watches_chat(self, session_id):
        """A turn of this chat ends: keep it for a draft while the drafts are on and a Console watches the chat."""
        with self.condition:
            return (not self.closed and bool(self.policy and self.policy["enabled"])
                    and any(sub.subject is not None and sub.subject["session_id"] == session_id
                            for sub in self.subscriptions.values()))

    def call(self, operation, caller, params):
        """One ``settings.*`` or ``chat.*`` call of *caller* (its connection context): checked against
        this installation and answered in the suggestion home's scope."""
        with suggestion_home(self.home):
            if not operation.endswith("unsubscribe") and params.get("install_id") != self.install_id():
                raise SuggestionRefused("installation_changed")
            result = _OPERATIONS[operation](self, caller, params)
        return {**{key: value for key, value in result.items() if key != "attempt_key"},
                **({"install_id": params["install_id"]} if "install_id" in params else {})}

    @staticmethod
    def key(subject):
        return json.dumps(subject, sort_keys=True)

    def settings_read(self):
        with self.condition:
            current = self.settings.read()
            current["policy_epoch"] = self.boot + ":" + current["settings_revision"]
            changed = self.policy is not None and self.policy != current
            self.policy = current
            if changed:
                self.pending.clear()
                self.states.clear()
            if changed:
                self._notify_settings(current)
                if not current["enabled"]:
                    self._disable_chats(current)
                else:
                    self.changed()
            if current["enabled"] and self._ensure_observer():
                self.changed()
            return current

    def settings_write(self, params):
        self.settings.write(params)
        return self.settings_read()

    def subscribe(self, context, subject=None):
        if context.emit is None:
            raise SuggestionRefused("push_unavailable")
        policy = self.settings_read()
        if subject is not None:
            if not policy["enabled"]:
                return self._state(subject, "disabled", policy)
            with suggestion_home(self.home):
                self.validate(subject)
        connection = context.connection_key
        with self.condition:
            if subject is not None and self.policy["policy_epoch"] != policy["policy_epoch"]:
                return self._state(subject, "disabled", self.policy)
            same = next((sub for sub in self.subscriptions.values()
                         if sub.context.connection_key == connection and sub.subject == subject), None)
            if same is None:
                family = [sub for sub in self.subscriptions.values() if (sub.subject is None) == (subject is None)]
                if len(family) >= 64 or (subject is not None and sum(sub.context.connection_key == connection for sub in family) >= 8):
                    raise SuggestionRefused("subscription_limit")
                same = Subscription(uuid4().hex, context, subject)
                self.subscriptions[same.id] = same
        result = policy if subject is None else self.read(subject)
        with self.condition:
            baseline = {**result, "subscription_id": same.id, "seq": 0}
        if subject is not None:
            with self.condition:
                self._ensure_observer()
            self._enqueue(subject)
        return baseline

    def _ensure_observer(self):
        if (not self.closed and self.observe is not None and self.cancel_observation is None
                and any(sub.subject is not None for sub in self.subscriptions.values())):
            self.cancel_observation = self.observe(self.on_frame, self.observation_lost)
            return True
        return False

    def observation_lost(self):
        """The existing liveness metadata tick reattaches a dropped shared sink."""
        with self.condition:
            if self.cancel_observation is not None:
                cancel, self.cancel_observation = self.cancel_observation, None
                cancel()
            self.pending.clear()
            for sub in list(self.subscriptions.values()):
                if sub.subject is not None:
                    self._publish(sub.subject, self._state(sub.subject, "none", self.policy, reason="source_unavailable"))

    def unsubscribe(self, context, subscription_id):
        with self.condition:
            sub = self.subscriptions.get(subscription_id)
            if sub is not None and sub.context.connection_key != context.connection_key:
                raise SuggestionRefused("foreign_subscription")
            self.subscriptions.pop(subscription_id, None)
            self._trim_unobserved()
        return {"contract": 1, "released": sub is not None}

    def release(self, connection):
        with self.condition:
            self.subscriptions = {key: sub for key, sub in self.subscriptions.items()
                                  if sub.context.connection_key != connection}
            self._trim_unobserved()

    def _trim_unobserved(self):
        observed = {self.key(sub.subject) for sub in self.subscriptions.values() if sub.subject is not None}
        if not observed and self.cancel_observation is not None:
            cancel, self.cancel_observation = self.cancel_observation, None
            cancel()
        for mapping in (self.states, self.pending, self.last_dispatch):
            for key in set(mapping) - observed - self.running:
                mapping.pop(key, None)

    def read(self, subject):
        policy = self.settings_read()
        if not policy["enabled"]:
            return self._state(subject, "disabled", policy)
        with suggestion_home(self.home):
            self.validate(subject)
        with self.condition:
            state = dict(self.states.get(self.key(subject), self._state(subject, "idle", policy)))
        if state.get("source_revision"):
            with suggestion_home(self.home):
                fresh = self.context_reader(subject)
            if fresh.get("source_revision") != state["source_revision"]:
                return self._state(subject, "none", policy, reason="source_changed")
        return state

    def dismiss(self, subject, params):
        state = self.read(subject)
        key = state.get("attempt_key")
        if key is None or state.get("entry_id") != params.get("entry_id"):
            raise SuggestionRefused("stale_revision")
        self.store.dismiss(key, params["entry_id"], params.get("expected_revision"))
        updated = {**state, "state": "none", "reason": "dismissed"}
        updated.pop("text", None)
        self._publish(subject, updated)
        return updated

    def request(self, context, subject, params):
        """One explicit Manual request from this connection's exact visible chat."""
        policy = self.settings_read()
        with suggestion_home(self.home):
            self.validate(subject)
        with self.condition:
            if params.get("expected_policy_epoch") != self.policy["policy_epoch"]:
                raise SuggestionRefused("stale_revision")
            if policy["mode"] != "manual" or policy != self.policy:
                raise SuggestionRefused("manual_mode_required")
            if not any(sub.subject == subject and sub.context.connection_key == context.connection_key
                       for sub in self.subscriptions.values()):
                raise SuggestionRefused("conversation_not_observed")
            accepted = self._enqueue(subject, requested=True)
            return {"contract": 1, "accepted": accepted, "policy_epoch": policy["policy_epoch"]}

    def changed(self, session_id=None):
        """A completed native operation invalidates visible subjects; no history on the caller."""
        with self.condition:
            subjects = {self.key(sub.subject): sub.subject for sub in self.subscriptions.values()
                        if sub.subject is not None and (session_id is None or sub.subject["session_id"] == session_id)}
        for subject in subjects.values():
            self._publish(subject, self._state(subject, "none", self.policy, reason="source_changed"))
            self._enqueue(subject)

    def on_frame(self, frame):
        """Observe the existing shared stream; never tail events independently."""
        kind = frame.get("type")
        relevant = {
            "hydrate": lambda: True,
            "persona_chat_turn": lambda: True,
            "patch": lambda: any(str(row.get("entity", "")).startswith("persona_chat") for row in frame.get("patches", [])),
            "delta": lambda: any(str(row.get("event", {}).get("type", "")).startswith(
                ("persona_chat.", "persona_chat_turn.", "realm.sync.")) for row in frame.get("events", [])),
        }.get(kind)
        if relevant is not None and relevant():
            self.changed(frame.get("root_chat_session_id"))

    def turn_changed(self, argv, *, started):
        if "--session-id" not in argv:
            return
        index = argv.index("--session-id") + 1
        if index >= len(argv):
            return
        with self.condition:
            subjects = {self.key(sub.subject): sub.subject for sub in self.subscriptions.values()
                        if sub.subject is not None and sub.subject["session_id"] == argv[index]}
        for subject in subjects.values():
            if started:
                self._publish(subject, self._state(subject, "none", self.policy, reason="turn_active"))
            else:
                self._enqueue(subject)

    def _enqueue(self, subject, *, requested=False):
        with self.condition:
            if self.closed or not self.policy or self.policy["mode"] != ("manual" if requested else "auto"):
                return False
            key = self.key(subject)
            if requested and (key in self.pending or key in self.running):
                return True
            if key not in self.pending and len(self.pending) >= 32:
                self._publish(subject, self._state(subject, "none", self.policy, reason="capacity_limited"))
                return False
            due = self.last_dispatch.get(key, 0) + self.policy["cooldown_seconds"]
            self.pending[key] = (subject, due, self.policy["policy_epoch"], requested)
            if requested:
                self._publish(subject, self._state(subject, "generating", self.policy))
            if self.pool is None:
                self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="console-suggestion")
                self.scheduler = Thread(target=self._schedule, name="console-suggestion-scheduler", daemon=True)
                self.scheduler.start()
            self.condition.notify_all()
            return True

    def _schedule(self):
        while True:
            with self.condition:
                if self.closed:
                    return
                eligible = [(key, value) for key, value in self.pending.items() if key not in self.running]
                if not eligible or len(self.running) >= 2:
                    self.condition.wait()
                    continue
                key, (subject, due, epoch, requested) = min(eligible, key=lambda item: item[1][1])
                delay = due - self.clock()
                if delay > 0:
                    self.condition.wait(min(delay, 60))
                    continue
                self.pending.pop(key)
                self.running.add(key)
                self.pool.submit(self._work, subject, expected_epoch=epoch, requested=requested)

    def _work(self, subject, *, expected_epoch=None, requested=False):
        key = self.key(subject)
        attempt = None
        owned = False
        base = None
        try:
            policy = self.settings_read()
            if (policy["mode"] != ("manual" if requested else "auto")
                    or (expected_epoch is not None and policy["policy_epoch"] != expected_epoch)
                    or not self._observed(subject)):
                return
            with suggestion_home(self.home):
                source = self.context_reader(subject)
            if source.get("reason"):
                self._publish(subject, self._state(subject, "none", policy, reason=source["reason"]))
                return
            attempt = attempt_key(subject, source, policy["settings_revision"])
            claimed = self.store.claim(attempt, subject, source["source_time"])
            base = {**self._state(subject, "generating", policy), "source_turn_id": source["source_turn_id"],
                    "source_revision": source["source_revision"], "attempt_key": attempt}
            if claimed == "capacity_limited":
                self._publish(subject, {**base, "state": "none", "reason": claimed})
                return
            if claimed == "existing":
                self._publish(subject, {**base, **(self.store.read(attempt) or {"state": "none"})})
                return
            owned = True
            with self.condition:
                current = self.settings_read()
                if (not current["enabled"] or current["policy_epoch"] != policy["policy_epoch"]
                        or not self._observed(subject)):
                    self.store.finish(attempt)
                    return
                self.last_dispatch[key] = self.clock()
            self._publish(subject, base)
            # Synchronous facade: UI cancellation invalidates publication but never
            # releases an outstanding provider slot early or closes a shared client.
            generated = self.generator(subject["session_id"], source["source_turn_id"])
            valid = self._source_current(subject, policy, source)
            self.store.finish(attempt, text=generated.get("text") if valid else None,
                              usage={"provider": generated.get("provider"), "model": generated.get("model")})
            if valid:
                self._publish(subject, {**base, **self.store.read(attempt)})
        except Exception as exc:  # health: allow BLE001 -- provider SDK boundary; log only class/reason, never provider credentials or prompts
            reason = suggestion_failure_reason(exc)
            logger.info("console_suggestion_failed reason=%s class=%s", reason, type(exc).__name__)
            if owned:
                try:
                    self.store.finish(attempt, reason=reason)
                    if self._source_current(subject, policy, source):
                        self._publish(subject, {**base, **self.store.read(attempt)})
                except Exception:  # health: allow BLE001 -- failed receipt storage must not escape the optional worker or expose source text
                    logger.info("console_suggestion_receipt_unavailable")
        finally:
            with self.condition:
                self.running.discard(key)
                self._trim_unobserved()
                self.condition.notify_all()

    def _source_current(self, subject, policy, source):
        """After a provider call: still enabled, same policy epoch, still observed — checked FIRST — and only
        then the native context re-read to see the source unchanged (RT-SUGGESTION-POST-CALL-CONTEXT-FENCE:
        a publication the policy or observation already invalidates pays no history read)."""
        current = self.settings_read()
        if not (current["enabled"] and current["policy_epoch"] == policy["policy_epoch"] and self._observed(subject)):
            return False
        with suggestion_home(self.home):
            fresh = self.context_reader(subject)
        return fresh.get("source_revision") == source["source_revision"]

    def _observed(self, subject):
        with self.condition:
            return not self.closed and any(sub.subject == subject for sub in self.subscriptions.values())

    @staticmethod
    def _state(subject, state, policy, **extra):
        return {"contract": 1, **subject, "state": state, "policy_epoch": policy["policy_epoch"], **extra}

    def _publish(self, subject, state):
        with self.condition:
            if (self.closed or not self.policy["enabled"] or state["policy_epoch"] != self.policy["policy_epoch"]
                    or not self._observed(subject)):
                return
            self.states[self.key(subject)] = state
            targets = [sub for sub in self.subscriptions.values() if sub.subject == subject]
        self._emit(targets, CHAT_PREFIX + ".changed", state)

    def _notify_settings(self, policy):
        with self.condition:
            targets = [sub for sub in self.subscriptions.values() if sub.subject is None]
        self._emit(targets, SETTINGS_PREFIX + ".changed", policy)

    def _disable_chats(self, policy):
        with self.condition:
            targets = [sub for sub in self.subscriptions.values() if sub.subject is not None]
            for sub in targets:
                self.subscriptions.pop(sub.id, None)
            self._trim_unobserved()
        for sub in targets:
            self._emit([sub], CHAT_PREFIX + ".changed", self._state(sub.subject, "disabled", policy))

    def _emit(self, targets, method, payload):
        for sub in targets:
            self.notifications.put(sub, method, payload)

    def _deliver(self, sub, method, payload):
        # The subscribe call's own serve authority, asked again live at each delivery (Allow access off releases).
        if authority_refusal(getattr(sub.context, "authority", None), method=method.removesuffix(".changed") + ".subscribe",
                             tier=TIER_CONSOLE) is not None:
            self.release(sub.context.connection_key)
            return
        with self.condition:
            if self.closed or payload["policy_epoch"] != self.policy["policy_epoch"]:
                return
            if sub.id not in self.subscriptions and payload.get("state") != "disabled":
                return
            sub.seq += 1
            frame = {**payload, "subscription_id": sub.id, "seq": sub.seq}
        frame.pop("attempt_key", None)
        try:
            sub.context.push(method, frame)
        except Exception:  # health: allow BLE001 -- arbitrary connection sink; release observer without leaking payloads or delaying a turn
            self.release(sub.context.connection_key)

    def close(self):
        watch_chats(None)
        self.notifications.close()
        with self.condition:
            self.closed = True
            self.subscriptions.clear()
            self.pending.clear()
            self._trim_unobserved()
            self.condition.notify_all()
        if self.pool is not None:
            self.pool.shutdown(wait=False, cancel_futures=True)


def _subject(params):
    if any(not isinstance(params.get(key), str) or not params[key].strip()
           for key in ("install_id", "persona_id", "persona_instance_id", "session_id", "client_scope")):
        raise SuggestionRefused("conversation_identity_required")
    return {key: params.get(key) for key in IDENTITY_KEYS}


#: ``settings.*`` and ``chat.*`` calls, by the name the serve registers each under its prefix.
OPERATIONS = ("settings.get", "settings.set", "settings.subscribe", "settings.unsubscribe",
              "chat.read", "chat.subscribe", "chat.unsubscribe", "chat.dismiss", "chat.request")

_OPERATIONS = {
    "settings.get": lambda service, caller, params: service.settings_read(),
    "settings.set": lambda service, caller, params: service.settings_write(params),
    "settings.subscribe": lambda service, caller, params: service.subscribe(caller),
    "settings.unsubscribe": lambda service, caller, params: service.unsubscribe(caller, params.get("subscription_id")),
    "chat.read": lambda service, caller, params: service.read(_subject(params)),
    "chat.subscribe": lambda service, caller, params: service.subscribe(caller, _subject(params)),
    "chat.unsubscribe": lambda service, caller, params: service.unsubscribe(caller, params.get("subscription_id")),
    "chat.dismiss": lambda service, caller, params: service.dismiss(_subject(params), params),
    "chat.request": lambda service, caller, params: service.request(caller, _subject(params), params),
}
