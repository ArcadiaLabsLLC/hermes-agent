"""The bounded process-scoped one-resident-agent-per-root registry."""

from __future__ import annotations

import copy
import logging
import os
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field as dataclass_field
from typing import Any, Callable, Iterable

from agent_runtime.chats.sessions.chat_activity import chat_turn_running, running_chat_turns
from agent_runtime.vocabulary import now_iso_micro
from agent_runtime.vocabulary import register_process_state

__layer__ = "stores"

logger = logging.getLogger(__name__)


@dataclass
class OwnedResidentActor:
    """Factory publication transfers this explicit resource to the registry."""
    agent: Any
    writer_lease: Any


@dataclass
class ResidentPersonaChatRuntime:
    root_session_id: str
    active_session_id: str
    signature: str
    revision: str
    agent: Any
    last_used_at: float
    created_at: float
    last_resumed_at: str
    turn_count: int = 0
    #: The per-component digest map the entry's ``signature`` was folded from
    #: (``mission_chat_actor_reuse_key.mission_chat_runtime_signature_digests``).
    #: Carried purely so the NEXT acquire can name the component that moved;
    #: it is never compared to decide reuse — the composite is the key, and a
    #: second authority for "are these the same actor" is how the two answers
    #: drift. Empty when the caller supplied none, in which case a mismatch
    #: reports the composite change and nothing more, honestly.
    signature_components: dict[str, str] = dataclass_field(default_factory=dict)
    #: Built by the chat-actor prewarm, not by a turn (h-chatperf). With
    #: ``turn_count == 0`` it is a prewarm no turn has used yet, and a
    #: signature change that discards it is a WASTED prewarm -- recorded as
    #: the prewarm's own outcome, not only as the turn's rebuild.
    prewarmed: bool = False
    writer_lease: Any = None
    #: The toolsets the actor was constructed from (the ``tool_contract``'s
    #: enabled list), so a ``tool_contract`` rebuild can NAME the toolsets that
    #: entered or left it. ``None`` when the caller supplied none.
    toolsets: tuple[str, ...] | None = None
    #: ``(lineage stamp, tip, history)`` read at the end of the last turn, stamp
    #: FIRST (``persona_chat_session.persona_chat_native_read``). The next turn
    #: takes ``history`` instead of re-reading SessionDB only when the store's
    #: stamp is still EQUAL — SessionDB stays the authority, the stamp is the
    #: guard (owner ruling 2026-10-10; lineage-stamp plan S3). ``None``: no stamp.
    native_snapshot: tuple[Any, str, list] | None = None


#: One line per rebuild whose cause is a moved signature component. Component
#: NAMES only, never digests and never values: the components include
#: prompt-adjacent material (the surface-prompt hash, the resolved tool
#: contract), and the diagnostic question is which input moved, not what it
#: moved to. Names come from a closed vocabulary — the keys of
#: ``mission_chat_runtime_signature_components``.
RESIDENT_SIGNATURE_DIFF_RECEIPT = "resident_signature_diff root=%s components=%s"
#: The ``tool_contract`` half of that line, said in names: which toolsets entered
#: and which left the actor's construction (``-`` for none — the contract then
#: moved in its blocked or deferred names). Toolset names are a registry
#: vocabulary, not prompt text. Only when both sides supplied their toolsets.
RESIDENT_TOOL_CONTRACT_DIFF_RECEIPT = "resident_tool_contract_diff root=%s toolsets_entered=%s toolsets_left=%s"


def _toolsets_or_none(toolsets: Iterable[str] | None) -> tuple[str, ...] | None:
    if toolsets is None:
        return None
    return tuple(sorted({str(name) for name in toolsets if str(name).strip()}))


def _signature_component_diff(
    before: Any, after: Any
) -> tuple[str, ...]:
    """The component NAMES whose digests differ between two signatures.

    A name present on one side only counts as moved — a composition that gained
    or lost a component is exactly the kind of change this receipt exists to
    make visible, and treating an absent digest as "unchanged" would hide it.

    Returns ``()`` when either side carries no component map, which is the
    honest answer for a caller that supplied none: the composite moved and this
    registry cannot say which part of it did.
    """

    left = before if isinstance(before, dict) else {}
    right = after if isinstance(after, dict) else {}
    if not left or not right:
        return ()
    missing = object()
    return tuple(
        sorted(
            name
            for name in set(left) | set(right)
            if left.get(name, missing) != right.get(name, missing)
        )
    )


#: h-chatperf: the chat-open prewarm's after-the-fact outcome. Only a TURN can
#: know its prewarmed actor was wasted, so the registry -- where the turn throws
#: it away -- writes the prewarm's receipt, in the prewarm's own line format.
OUTCOME_DISCARDED_SIGNATURE_MISMATCH = "discarded_signature_mismatch"
PREWARM_DISCARDED_RECEIPT = "persona_chat_actor_prewarm root=%s outcome=%s components=%s"


def _record_prewarm_discard(root_session_id: str, components: tuple[str, ...]) -> None:
    try:
        logger.info(
            PREWARM_DISCARDED_RECEIPT,
            root_session_id,
            OUTCOME_DISCARDED_SIGNATURE_MISMATCH,
            ",".join(components) or "unknown",
        )
    except Exception:  # pragma: no cover - an instrument never fails a turn
        pass


#: The registry's own lifecycle vocabulary, read by name in :meth:`transition`.
#: Not ``states.TaskState``/``RunState``: ``failed`` is spelled there too, for a
#: different question (program batch-1 rule: a fork-wide word is named in its
#: single reader, never enum-ised).
#: ``busy`` is not here: whether a turn runs is the chat's activity (``chats.chat_turn_running``), resident or
#: not, and :class:`ServeChatRuntimeObserver` lays it over these.
RUNTIME_STATES: tuple[str, ...] = ("cold", "hot", "failed")
RUNTIME_STATE_FAILED = "failed"


class PersonaChatRuntimeRegistry:
    """Bounded process-scoped one-resident-agent-per-root registry."""

    def __init__(self, *, max_entries: int = 8, ttl_seconds: float = 900.0):
        self.max_entries = max(1, int(max_entries))
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self._entries: OrderedDict[str, ResidentPersonaChatRuntime] = OrderedDict()
        self._transitions: dict[str, dict[str, Any]] = {}
        #: root -> the component names of the last prewarmed actor a turn
        #: discarded, until :meth:`take_prewarm_discard` collects it.
        self._prewarm_discards: dict[str, tuple[str, ...]] = {}
        self._lock = threading.RLock()

    def acquire(
        self,
        *,
        root_session_id: str,
        active_session_id: str,
        signature: str,
        revision: str,
        factory: Callable[[], Any],
        signature_components: dict[str, str] | None = None,
        prewarm: bool = False,
        writer_generation: Any = None,
        toolsets: Iterable[str] | None = None,
    ) -> tuple[ResidentPersonaChatRuntime, bool, str | None, tuple[str, ...]]:
        """Reuse this root's actor, or build one. Reports WHY, and WHAT moved.

        The fourth element is the component NAMES that differ between the
        stored entry's signature and this caller's — empty for every outcome
        except a ``runtime_signature_changed`` rebuild whose caller supplied a
        component map on BOTH sides. It is a receipt, not a decision: reuse is
        decided by the composite ``signature`` exactly as before, because two
        authorities for "is this the same actor" is how the two answers drift.
        """

        now = time.monotonic()
        components = dict(signature_components or {})
        constructed_toolsets = _toolsets_or_none(toolsets)
        with self._lock:
            if getattr(self, "_closed", False):
                raise RuntimeError("resident runtime registry is closed")
            self._evict_expired(now)
            entry = self._entries.pop(root_session_id, None)
            rebuild_reason = None
            signature_diff: tuple[str, ...] = ()
            if entry is not None and entry.signature != signature:
                rebuild_reason = "runtime_signature_changed"
                signature_diff = _signature_component_diff(
                    entry.signature_components, components
                )
                if signature_diff:
                    logger.info(
                        RESIDENT_SIGNATURE_DIFF_RECEIPT,
                        root_session_id,
                        ",".join(signature_diff),
                    )
                if "tool_contract" in signature_diff and None not in (entry.toolsets, constructed_toolsets):
                    before, after = set(entry.toolsets), set(constructed_toolsets)
                    logger.info(
                        RESIDENT_TOOL_CONTRACT_DIFF_RECEIPT,
                        root_session_id,
                        ",".join(sorted(after - before)) or "-",
                        ",".join(sorted(before - after)) or "-",
                    )
                if entry.prewarmed and entry.turn_count == 0 and not prewarm:
                    self._prewarm_discards[root_session_id] = signature_diff
                    _record_prewarm_discard(root_session_id, signature_diff)
                self._close_entry(entry)
                entry = None
            elif entry is not None and (entry.revision != revision or entry.active_session_id != active_session_id):
                rebuild_reason = "disk_revision_changed"
                self._close_entry(entry)
                entry = None
            elif entry is not None and (
                writer_generation is not None if entry.writer_lease is None
                else not entry.writer_lease.serves(writer_generation)
            ):
                rebuild_reason = "writer_generation_changed"
                self._close_entry(entry)
                entry = None
            reused = entry is not None
            built = None
            try:
                if entry is None:
                    built = factory()
                    actor = built.agent if isinstance(built, OwnedResidentActor) else built
                    writer_lease = built.writer_lease if isinstance(built, OwnedResidentActor) else None
                    entry = ResidentPersonaChatRuntime(
                        root_session_id=root_session_id,
                        active_session_id=active_session_id,
                        signature=signature,
                        revision=revision,
                        agent=actor,
                        writer_lease=writer_lease,
                        created_at=now,
                        last_used_at=now,
                        last_resumed_at=now_iso_micro(),
                        signature_components=components,
                        prewarmed=bool(prewarm),
                        toolsets=constructed_toolsets,
                    )
                    self._record_transition(
                        root_session_id, "cold", "rebuilt" if rebuild_reason else "rehydrated"
                    )
                entry.last_used_at = now
                self._entries[root_session_id] = entry
            except BaseException:
                self._entries.pop(root_session_id, None)
                if entry is not None:
                    self._close_entry(entry)
                elif isinstance(built, OwnedResidentActor):
                    self._close_actor(built.agent, built.writer_lease)
                raise
            while len(self._entries) > self.max_entries:
                evicted_root, evicted = self._entries.popitem(last=False)
                self._close_entry(evicted)
                self._record_transition(evicted_root, "cold", "evicted")
            return entry, reused, rebuild_reason, signature_diff

    def resident_agent(self, root_session_id: str, *, signature: str) -> Any:
        """The actor this root's next turn would REUSE under ``signature``, else ``None``.

        A peek: no LRU touch, no eviction, no transition. An entry built under a
        different signature is the actor that turn will DISCARD, so it answers
        ``None`` rather than describe a form the turn will not run.

        LOCK-FREE on purpose: ``acquire`` holds ``_lock`` across ``factory()`` (seconds for
        an MCP-admitting build or a prewarm), and this peek runs on every turn's context
        build, so taking the lock would queue a turn behind ANOTHER root's actor build. One
        ``dict.get`` is atomic, and an entry is built whole before it is stored (its
        ``signature`` and ``agent`` never change afterwards); a root mid-rebuild is popped,
        so it reads ``None`` — no settled receipt yet.
        """

        entry = self._entries.get(root_session_id)
        if entry is None or entry.signature != signature:
            return None
        return entry.agent

    def resident_native_history(self, root_session_id: str, *, stamp: Any) -> tuple[str, list] | None:
        """``(tip, history)`` the resident actor last read, when ``stamp`` still equals its stamp.

        The WHOLE stamp is compared — epoch, tip, lineage AND every session's revision:
        an in-place repair of an ancestor moves only that session's revision. A deep
        copy is handed out, so the turn may mutate it freely. Lock-free, like
        :meth:`resident_agent`: one ``dict.get`` and an attribute read of a tuple that
        is replaced whole, never mutated.
        """

        if stamp is None:
            return None
        entry = self._entries.get(root_session_id)
        snapshot = entry.native_snapshot if entry is not None else None
        if snapshot is None or snapshot[0] != stamp:
            return None
        return snapshot[1], copy.deepcopy(snapshot[2])

    def take_prewarm_discard(self, root_session_id: str) -> tuple[str, ...] | None:
        """The components of the prewarmed actor the last acquire discarded, once.

        ``None`` when the last rebuild of this root did not discard an unused
        prewarm. Popped, so one discard is reported on exactly one turn.
        """

        with self._lock:
            return self._prewarm_discards.pop(root_session_id, None)

    def finish(
        self,
        root_session_id: str,
        *,
        active_session_id: str,
        revision: str,
        native_snapshot: tuple[Any, str, list] | None = None,
    ) -> None:
        with self._lock:
            entry = self._entries.get(root_session_id)
            if entry is None:
                return
            tip_advanced = entry.active_session_id != active_session_id
            entry.active_session_id = active_session_id
            entry.revision = revision
            entry.native_snapshot = native_snapshot if native_snapshot and native_snapshot[0] is not None else None
            entry.last_used_at = time.monotonic()
            entry.turn_count += 1
            self._entries.move_to_end(root_session_id)
            self._record_transition(
                root_session_id,
                "hot",
                "tip_advanced" if tip_advanced else None,
            )

    def transition(self, root_session_id: str, state: str) -> None:
        """Record process-local lifecycle truth for an owning serve observer."""

        if state not in RUNTIME_STATES:
            raise ValueError(f"invalid persona chat runtime state: {state}")
        with self._lock:
            self._record_transition(
                root_session_id,
                state,
                RUNTIME_STATE_FAILED if state == RUNTIME_STATE_FAILED else None,
            )

    def evict(self, root_session_id: str) -> bool:
        with self._lock:
            entry = self._entries.pop(root_session_id, None)
            removed = entry is not None
            if entry is not None:
                self._close_entry(entry)
            self._record_transition(root_session_id, "cold", "evicted")
            return removed

    def observation(self, root_session_id: str, *, owning_process: bool) -> dict[str, Any]:
        if not owning_process:
            return {
                "runtime_state": "unknown",
                "runtime_observer_id": "external_cli",
                "runtime_observed_at": now_iso_micro(),
            }
        with self._lock:
            entry = self._entries.get(root_session_id)
            transition = self._transitions.get(root_session_id) or {}
            state = transition.get("state") or ("hot" if entry else "cold")
            return {
                "runtime_state": state,
                "last_runtime_transition": transition.get("transition"),
                "runtime_observer_id": f"serve:{os.getpid()}",
                "runtime_observed_at": now_iso_micro(),
                "active_session_id": entry.active_session_id if entry else None,
                "last_resumed_at": entry.last_resumed_at if entry else None,
            }

    def export_observations(self) -> dict[str, Any]:
        """Every root this registry would answer other than ``cold``, for a process
        that builds rows on this one's behalf (:class:`RecordedRuntimeObserver`)."""

        with self._lock:
            roots: dict[str, dict[str, Any]] = {}
            for root in set(self._entries) | set(self._transitions):
                entry = self._entries.get(root)
                transition = self._transitions.get(root) or {}
                roots[root] = {
                    "runtime_state": transition.get("state") or ("hot" if entry else "cold"),
                    "last_runtime_transition": transition.get("transition"),
                    "active_session_id": entry.active_session_id if entry else None,
                    "last_resumed_at": entry.last_resumed_at if entry else None,
                }
        return {"observer_id": f"serve:{os.getpid()}", "roots": roots}

    def _record_transition(
        self, root_session_id: str, state: str, transition: str | None = None
    ) -> None:
        previous = self._transitions.get(root_session_id) or {}
        self._transitions[root_session_id] = {
            "state": state,
            "transition": transition or previous.get("transition"),
        }

    def close(self) -> None:
        """Retire every resident resource before replacing or disabling this owner."""
        with self._lock:
            self._closed = True
            entries, self._entries = self._entries, OrderedDict()
            failure = None
            for root, entry in entries.items():
                try:
                    self._close_entry(entry)
                    self._record_transition(root, "cold", "evicted")
                except BaseException as exc:
                    failure = failure or exc
            if failure is not None:
                raise failure

    @staticmethod
    def _close_entry(entry: ResidentPersonaChatRuntime) -> None:
        PersonaChatRuntimeRegistry._close_actor(entry.agent, entry.writer_lease)

    @staticmethod
    def _close_actor(agent, writer_lease) -> None:
        try:
            actor = getattr(agent, "_operator_gateway_actor", agent)
            close = getattr(actor, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        finally:
            if writer_lease is not None:
                writer_lease.close()

    def _evict_expired(self, now: float) -> None:
        expired = [key for key, value in self._entries.items() if now - value.last_used_at > self.ttl_seconds]
        for key in expired:
            entry = self._entries.pop(key, None)
            if entry is not None:
                self._close_entry(entry)
            self._record_transition(key, "cold", "evicted")


class _RegistrySlot:
    """The serve's one resident-chat registry (``None``: resident chats off, or no serve),
    and whether the serve set it up (on or off); the idle keeper arms on the latter."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.registry: PersonaChatRuntimeRegistry | None = None
        self.initialized = False

    def install(self, registry: PersonaChatRuntimeRegistry | None, *, initialized: bool) -> None:
        """Hold ``registry`` and close the one it replaces."""

        with self._lock:
            previous, self.registry, self.initialized = self.registry, registry, initialized
        if previous is not None:
            previous.close()

    def reset(self) -> None:
        self.install(None, initialized=False)


_SLOT = _RegistrySlot()
register_process_state(__name__, _SLOT.reset, holds=("_SLOT",))


def initialize_persona_chat_runtime_registry(
    *, enabled: bool = True, max_entries: int = 8, ttl_seconds: float = 1800.0
) -> PersonaChatRuntimeRegistry | None:
    _SLOT.install(
        PersonaChatRuntimeRegistry(max_entries=max_entries, ttl_seconds=ttl_seconds) if enabled else None,
        initialized=True,
    )
    # h-idle-turn: the idle keeper (policy) asks this store whether the serve set it up.
    # Resident chats on or off (owner ruling 2026-10-16): a serve without them pays a
    # handshake after every 20 s pause otherwise.
    from agent_runtime.chat_turn import idle_turn_keeper

    idle_turn_keeper.bind_registry_live(lambda: _SLOT.initialized, resident=lambda: _SLOT.registry is not None)
    return _SLOT.registry


def persona_chat_runtime_registry() -> PersonaChatRuntimeRegistry | None:
    return _SLOT.registry


def reset_persona_chat_runtime_registry() -> None:
    """No resident-chat registry, the one a fresh import has; close what was there."""

    _SLOT.reset()


class RecordedRuntimeObserver:
    """The serve's registry as one export, answering :meth:`observation` exactly as
    the serve would (its ``serve:<pid>`` observer, its states; ``cold`` for any root
    it holds nothing for). The snapshot worker builds history rows with it: the
    worker owns no resident chat, so its own registry would say nothing true."""

    def __init__(self, recorded: dict[str, Any]) -> None:
        self._observer_id = str(recorded.get("observer_id") or "")
        roots = recorded.get("roots")
        self._roots = dict(roots) if isinstance(roots, dict) else {}

    def observation(self, root_session_id: str, *, owning_process: bool) -> dict[str, Any]:
        if not owning_process:
            return {
                "runtime_state": "unknown",
                "runtime_observer_id": "external_cli",
                "runtime_observed_at": now_iso_micro(),
            }
        row = self._roots.get(root_session_id) or {}
        return {
            "runtime_state": row.get("runtime_state") or "cold",
            "last_runtime_transition": row.get("last_runtime_transition"),
            "runtime_observer_id": self._observer_id,
            "runtime_observed_at": now_iso_micro(),
            "active_session_id": row.get("active_session_id"),
            "last_resumed_at": row.get("last_resumed_at"),
        }


_RECORDED_OBSERVER: ContextVar[RecordedRuntimeObserver | None] = ContextVar(
    "persona_chat_recorded_runtime_observer", default=None
)


class ServeChatRuntimeObserver:
    """The serve's answer for a chat's runtime: ``busy`` while a turn of it runs (``chats.chat_turn_running``),
    else the resident registry's state, else ``cold``; resident chats on or off."""

    def __init__(self, registry: PersonaChatRuntimeRegistry | None) -> None:
        self._registry = registry

    def observation(self, root_session_id: str, *, owning_process: bool) -> dict[str, Any]:
        if not owning_process:
            return {
                "runtime_state": "unknown",
                "runtime_observer_id": "external_cli",
                "runtime_observed_at": now_iso_micro(),
            }
        if self._registry is not None:
            row = self._registry.observation(root_session_id, owning_process=True)
        else:
            row = {
                "runtime_state": "cold",
                "last_runtime_transition": None,
                "runtime_observer_id": f"serve:{os.getpid()}",
                "runtime_observed_at": now_iso_micro(),
                "active_session_id": None,
                "last_resumed_at": None,
            }
        # MUTATION: drop this overlay and test_a_running_turn_reads_busy_on_both_chat_lists reads cold mid-turn.
        if chat_turn_running(root_session_id):
            row["runtime_state"] = "busy"
        return row

    def export_observations(self) -> dict[str, Any]:
        """Every root this observer would answer other than ``cold``, for a process that builds rows on this
        one's behalf (:class:`RecordedRuntimeObserver`)."""

        recorded = (
            self._registry.export_observations() if self._registry is not None
            else {"observer_id": f"serve:{os.getpid()}", "roots": {}}
        )
        roots = recorded["roots"]
        for root in running_chat_turns():
            roots[root] = dict(roots.get(root) or {}, runtime_state="busy")
        return recorded


def _serve_observer() -> ServeChatRuntimeObserver | None:
    """The serve's observer once the serve set up its registry slot (resident chats on or off), else ``None``."""

    return ServeChatRuntimeObserver(_SLOT.registry) if _SLOT.initialized else None


def export_runtime_observations() -> dict[str, Any] | None:
    """This process's chat runtime as a worker request carries it; ``None`` = not a serve."""

    observer = _serve_observer()
    return None if observer is None else observer.export_observations()


@contextmanager
def recorded_runtime_registry(recorded: dict[str, Any] | None):
    """Answer :func:`persona_chat_runtime_observer` from ``recorded`` (the worker's side)."""

    token = _RECORDED_OBSERVER.set(RecordedRuntimeObserver(recorded) if isinstance(recorded, dict) else None)
    try:
        yield
    finally:
        _RECORDED_OBSERVER.reset(token)


def persona_chat_runtime_observer() -> ServeChatRuntimeObserver | RecordedRuntimeObserver | None:
    """Who answers a history row's runtime observation: the serve's export when a
    worker build carries one, else this serve's observer (``None`` off a serve)."""

    recorded = _RECORDED_OBSERVER.get()
    return recorded if recorded is not None else _serve_observer()
