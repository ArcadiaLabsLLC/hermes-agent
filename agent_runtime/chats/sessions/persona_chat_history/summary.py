"""``persona_chat_history_summary``: the persona's chat sessions, newest first, with their bound instance.

Separate because it is the roster entry point (snapshot, status, peer
directory, the agent-chat tool) and composes the row stores below it.
"""

from __future__ import annotations

from contextlib import nullcontext

import time
from dataclasses import dataclass, field
from typing import Any, Iterable

from agent_runtime.chats.sessions import chat_heads
from agent_runtime.chats.sessions import chat_session_db
from agent_runtime.vocabulary import iso_timestamp
from agent_runtime.vocabulary import PersonaInstance
from agent_runtime.vocabulary import ProjectionAccountant
from agent_runtime.vocabulary import safe_assignment_text, safe_assignment_token
from agent_runtime.chats.sessions.persona_chat_identity import PERSONA_CHAT_SESSION_SOURCE
from agent_runtime.chats.sessions.conversation_owner import owner_admits, session_client_scope
from agent_runtime.chats.sessions.episode_marks import mark_lens_episodes
from agent_runtime.chats.sessions.persona_chat_history.history_rows import (
    _get_session_row,
    chat_history_row,
    _infer_persona_id,
    list_chat_sessions,
    _model_config,
    persisted_persona_instance_id,
    _persona_chat_candidate_sort_key,
    _session_rows_by_id,
)
from agent_runtime.chats.sessions.persona_chat_history.vocabulary import DEFAULT_PERSONA_CHAT_MESSAGE_TAIL, RECENT_CHATS_POOL_MARGIN, RECENT_CHATS_LIMIT, canonical_chat_persona_id

__layer__ = "lanes"
__all__ = [
    "Candidate",
    "HistorySummary",
    "LiveChats",
    "live_chat_roots",
    "live_chats",
    "persona_chat_frame_history",
    "persona_chat_history_summary",
]


def persona_chat_frame_history(*, timings: dict[str, int] | None = None, also_pinned: frozenset[str] = frozenset(),
                               **kwargs: Any) -> list[dict[str, Any]]:
    """The bounded chat read: :data:`RECENT_CHATS_LIMIT` recent chats, live ones pinned.

    The rows ``runtime.persona.chat.list`` / ``.get`` (``chat_list``) and the operator channel reads
    (``operator_channels.listing``) build from, per call (owner ruling 2026-11-22, lane w1122f-agentlist).

    Every row carries ``clarify_token``: the chat's waiting question's token, or ``None``
    (RT-FU-THE-AGENT-LIST-SAYS-WHICH-CHATS-WAIT-FOR-YOUR-ANSWER). A chat with a waiting question
    is always pinned, so a chat absent from this read waits for nothing, and Eternia's chat list
    reads the flag here instead of one ``conversation.read`` per chat. Titles only still holds:
    the token, never the question.

    ``also_pinned`` pins more chats beside the live ones, each read by id: the one-chat read
    (``chat_list.read_persona_chat``) pins its chat so an old one still gets its row.
    """

    started = time.perf_counter()
    live = live_chats()
    if timings is not None:
        # The split receipt's ``pins_ms``: the live-chat reads, apart from the store read.
        timings["pins_ms"] = int((time.perf_counter() - started) * 1000)
    # Titles only (owner ruling 2026-11-23): these rows carry no transcript, so the read never
    # loads one (RT-FU-EVERY-NEKO-REPLY-RE-READS-THE-WHOLE-LIVE-CHAT-BEFORE-ETERNIA-SHOWS-IT).
    rows = persona_chat_history_summary(
        limit=RECENT_CHATS_LIMIT, pinned_session_ids=live.roots | also_pinned, keep_every_pin=True, transcript=False,
        **kwargs)
    for row in rows:
        if isinstance(row, dict):
            # MUTATION: stamp ``None`` here and test_a_waiting_question_puts_its_token_on_its_chats_row reddens.
            row["clarify_token"] = live.waiting.get(str(row.get("session_id") or ""))
            live.mark_running(row)
    return rows


@dataclass(frozen=True)
class LiveChats:
    """What :func:`live_chats` read: the pinned roots, each waiting question's token by chat, and the chats the
    session owner runs a turn of (a turn of this process is the row's own runtime observation)."""

    roots: frozenset[str]
    waiting: dict[str, str]
    owner_running: frozenset[str] = frozenset()

    def mark_running(self, row: dict[str, Any]) -> None:
        if row.get("session_id") in self.owner_running:
            row["runtime_state"] = "busy"


def live_chat_roots() -> frozenset[str]:
    """The chats the bounded chat read keeps however old (:func:`live_chats`)."""

    return live_chats().roots


def live_chats() -> LiveChats:
    """Chats the bounded chat read keeps however old: a turn in flight, or a question waiting.

    A turn in flight: any journal record read as in flight (``inflight_turn_rows``).
    A waiting question: a chat whose newest turn asked a question still open and not moved past
    (``clarify_waiting``); its token, the asking turn's id, is kept by chat; a chat on the session owner carries its
    question's prompt id. Each read fails open to "none" — a pin is a promotion,
    never a gate.
    """

    roots: set[str] = set()
    waiting: dict[str, str] = {}
    try:
        from agent_runtime.chat_turn import inflight_turn_rows

        # MUTATION: drop this update and test_an_old_chat_with_a_turn_in_flight_stays_in_the_frame reddens.
        roots.update(row["session_id"] for row in inflight_turn_rows() if row.get("session_id"))
    except Exception:
        pass
    try:
        from agent_runtime.chat_turn import open_clarify_tickets

        # MUTATION: drop this loop and test_an_old_chat_with_a_waiting_question_stays_in_the_frame reddens.
        for ticket in open_clarify_tickets():
            roots.add(ticket["chat_session_id"])
            waiting[ticket["chat_session_id"]] = ticket["clarify_token"]
    except Exception:
        pass
    from agent_runtime.store import owner_work

    running = frozenset(chat.session_id for chat in owner_work().chats)
    return LiveChats(frozenset(roots) | running, waiting, running)


def persona_chat_history_summary(
    *,
    persona_instances: Iterable[PersonaInstance],
    session_db: Any | None = None,
    limit: int = 50,
    message_tail: int = DEFAULT_PERSONA_CHAT_MESSAGE_TAIL,
    accountant: ProjectionAccountant | None = None,
    omitted_session_ids: set[str] | None = None,
    client_scope: str | None = None,
    only_instance_ids: frozenset[str] | None = None,
    only_session_ids: frozenset[str] | None = None,
    omitted_ranked: list[str] | None = None,
    pinned_session_ids: frozenset[str] = frozenset(),
    keep_every_pin: bool = False,
    transcript: bool = True,
    reader: Any = None,
) -> list[dict[str, Any]]:
    """Return redaction-safe persona chat-history rows for Harness snapshots.

    The Harness snapshot is the Launcher contract boundary. This helper only
    projects sessions already bound to a persona instance; it includes a
    bounded redaction-safe message tail and never starts/ticks a model turn. The
    optional ``session_db`` parameter keeps tests hermetic and lets production
    attach a scoped chat reader lazily.

    Built by :class:`HistorySummary`: index the instances, then the candidates
    from the session pools and the bound sessions, then the activity bound.
    (The ``task_bound`` synthetic mission row, its ``persona_assignments`` R3
    anchor and its ``task_id`` key retired with RT-TASK-BOUND-MISSION-LANES.)

    ``only_instance_ids`` narrows the HYDRATED rows to those instances (the
    harness query core's per-instance read). The FULL instance list still goes
    in, because attribution needs it: a session is matched to its own instance
    before the narrowing, so passing one instance alone would let its persona
    fallback adopt a sibling instance's session.

    The bound keeps ``limit`` rows ranked by activity (:meth:`HistorySummary.activity_key`):
    every instance's bound chat first, then the most recently
    active, so a chat in use is never omitted for being old. The kept rows are
    still EMITTED in creation order — the directory's order contract.

    ``only_session_ids`` narrows AFTER the activity bound, where
    ``only_instance_ids`` narrows before it: every candidate is ranked exactly as
    the full core ranks it, ``omitted_session_ids`` is filled from that whole
    ranking, and only then are the visible rows cut to the named sessions. So a
    named session the core's bound would omit yields NO row here and lands in
    ``omitted_session_ids`` — the full core's answer for it, by construction
    (``chat_list.read_persona_chat``'s one-chat read).

    ``omitted_ranked``, when given, is filled with the same omitted ids in the
    bound's own rank order, highest first: the rows nearest the bound, which a
    newly active root pushes out.

    ``pinned_session_ids`` rank beside every instance's bound chat, above recency: the bounded
    chat read pins a chat with a turn in flight or a waiting question (:func:`persona_chat_frame_history`).
    ``keep_every_pin`` keeps every pinned chat and ``limit`` chats beside them, rather than
    ``limit`` chats in all, so no pin is ever cut.

    ``reader`` (``agent_recall.RecallReader``), for an agent's own tool: the chats it may not read are no candidates.
    """

    summary = HistorySummary(
        persona_instances=persona_instances,
        limit=limit,
        message_tail=message_tail,
        accountant=accountant,
        omitted_session_ids=omitted_session_ids,
        client_scope=client_scope,
        reader=reader,
        only_instance_ids=only_instance_ids,
        only_session_ids=only_session_ids,
        omitted_ranked=omitted_ranked,
        pinned_session_ids=frozenset(pinned_session_ids or ()),
        keep_every_pin=keep_every_pin,
        transcript=transcript,
    )
    summary.index_instances()
    # A summary is a read: the fallback attaches an existing store read-only
    # (``open_chat_session_db``'s read door), never a second writer open.
    source = nullcontext(session_db) if session_db is not None else chat_session_db.chat_session_db_read_scope()
    with source as db:
        if db is None:
            if session_db is None and not chat_session_db.chat_session_store_exists():
                summary.account_absent_store()
            return []
        # Cross-agent fan-out (chat-head plan §2.4): every ``per_profile`` head of a
        # live instance OR a retired holder opened once, read-only; its holders read
        # from it, everyone else from ``db``. Heads first, so a head's copy outranks a
        # leftover in ``db``.
        with chat_heads.holder_read_heads(
            summary.instances_by_id.values(), retired=summary.retired, process_db=db
        ) as head_reads:
            summary.head_reads = head_reads
            for head in {id(read): read for read in head_reads.values()}.values():
                if head.db is not None:
                    summary.session_candidates(head.db, head=head)
            summary.session_candidates(db)
            summary.bound_candidates(db)
            return summary.rows(db)


#: One candidate row: ``(raw session row, instance, session id)``.
Candidate = tuple[dict[str, Any], PersonaInstance, str]


@dataclass
class HistorySummary:
    """One roster build: the instance indexes, the candidates, and the dedupe set."""

    persona_instances: Iterable[PersonaInstance]
    limit: int
    message_tail: int
    accountant: ProjectionAccountant | None
    omitted_session_ids: set[str] | None
    client_scope: str | None = None
    reader: Any = None
    only_instance_ids: frozenset[str] | None = None
    only_session_ids: frozenset[str] | None = None
    omitted_ranked: list[str] | None = None
    #: Chats ranked with the bound ones, above recency (a live turn, a waiting question).
    pinned_session_ids: frozenset[str] = frozenset()
    keep_every_pin: bool = False
    #: ``False``: the bounded chat read's titles-only rows (:func:`history_rows.chat_history_row`).
    transcript: bool = True
    bound_by_session: dict[str, PersonaInstance] = field(default_factory=dict)
    instances_by_id: dict[str, PersonaInstance] = field(default_factory=dict)
    instances_by_persona: dict[str, PersonaInstance] = field(default_factory=dict)
    # Candidate discovery/accounting stays lightweight. Message tails, lineage,
    # and runtime observations are hydrated only after the activity bound
    # is applied; on a busy runtime this avoids reading every historical chat to
    # render the newest 50.
    candidates: list[Candidate] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    # Root session id -> freshest activity of its compression descendants, folded
    # from the pool rows the candidate loop already skips (no extra read).
    activity_by_root: dict[str, str] = field(default_factory=dict)
    #: Instance id -> its ``per_profile`` head (``chat_heads.HeadRead``);
    #: an instance absent here reads from the process handle.
    head_reads: dict[str, Any] = field(default_factory=dict)
    #: Sessions listed under a RETIRED holder (their row is the holder's archive record)
    #: (RT-AN-AGENTS-SAVED-CHATS-STAY-IN-CHAT-HISTORY-AFTER-THE-COPY-THAT-HELD-THEM-IS-RETIRED).
    retired_holder_sessions: set[str] = field(default_factory=set)
    #: The retired holders this build meets: the archive listing read AT MOST ONCE per build and
    #: each tombstone decoded once, shared by the head fan-out and the retired-holder arm.
    retired: chat_heads.RetiredHolders = field(default_factory=chat_heads.RetiredHolders)
    #: Persona-chat roots the recent-chats pool did not read (counted, not listed): the bounded
    #: read keeps the recent chats and the pins, so the rest of the store is a ``COUNT(*)``, not a walk.
    unread_roots: int = 0

    def _head_of(self, instance: Any) -> Any:
        return self.head_reads.get(safe_assignment_text(getattr(instance, "id", None), limit=160) or "")

    def _db_for(self, instance: Any, db: Any) -> Any:
        head = self._head_of(instance)
        return db if head is None else head.db

    def index_instances(self) -> None:
        for instance in self.persona_instances:
            instance_id = safe_assignment_text(getattr(instance, "id", None), limit=160)
            if instance_id:
                self.instances_by_id[instance_id] = instance
            persona_id = canonical_chat_persona_id(getattr(instance, "persona_id", None))
            if persona_id:
                self.instances_by_persona[persona_id] = instance
            session_id = safe_assignment_text(
                getattr(instance, "default_chat_session_id", None), limit=200
            )
            if session_id:
                self.bound_by_session[session_id] = instance

    def _session_pool(self, db: Any) -> list[Any]:
        if self.keep_every_pin:
            # MUTATION: drop this arm and test_the_frame_reads_one_recent_page_and_its_pins_by_id
            # reddens (every page of the store is read again).
            return self._recent_pool(db)
        pool_size = max(self.limit * 4, len(self.bound_by_session), 1)
        broad_sessions = list_chat_sessions(
            db,
            exclude_sources=["tool"],
            limit=pool_size,
            include_children=False,
        )
        # Every source chat participates in omission accounting, including older
        # sessions outside the displayed window. The display cap applies later.
        source_sessions = []
        offset = 0
        while True:
            page = list_chat_sessions(
                db, source=PERSONA_CHAT_SESSION_SOURCE, limit=pool_size,
                include_children=True, order_by_last_active=True, offset=offset,
            )
            source_sessions.extend(page)
            if len(page) < pool_size:
                break
            offset += len(page)
        try:
            return list(source_sessions) + list(broad_sessions)
        except Exception:
            return list(broad_sessions)

    def _recent_pool(self, db: Any) -> list[Any]:
        """The bounded chat read's pool: the recent chats as ONE activity-ordered page, then its pins by id.

        Owner ruling 2026-11-22: "it should just get the recent 10 chat names". The page is read
        until it holds ``limit`` + :data:`RECENT_CHATS_POOL_MARGIN` roots that are not pins (one page,
        but for a store whose recent rows are mostly compression children); the margin keeps the
        best-ranked omitted roots the full walk's answer. Every
        pin (a bound chat, a live turn, a waiting question, a chat read by id) and every root
        a read child names that the page missed is then read BY ID, in the same projection. The
        store's other persona-chat roots are counted once for the ``limit`` drop, never read.
        """

        page_size = max(self.limit * 4, 1)
        pinned = set(self.bound_by_session) | set(self.pinned_session_ids) | set(self.only_session_ids or ())
        rows: list[Any] = []
        seen: set[str] = set()
        named_roots: set[str] = set()
        recent_roots: set[str] = set()
        offset = 0
        while True:
            page = list_chat_sessions(
                db, source=PERSONA_CHAT_SESSION_SOURCE, limit=page_size,
                include_children=True, order_by_last_active=True, offset=offset,
            )
            for raw in page:
                if not isinstance(raw, dict):
                    continue
                rows.append(raw)
                session_id = safe_assignment_text(raw.get("id"), limit=200)
                if not session_id:
                    continue
                seen.add(session_id)
                root_meta = _model_config(raw.get("model_config")).get("mission_chat_root_id")
                root_id = (safe_assignment_text(root_meta, limit=200) if root_meta else None) or session_id
                named_roots.add(root_id)
                if root_id not in pinned:
                    recent_roots.add(root_id)
            if len(page) < page_size or len(recent_roots) >= self.limit + RECENT_CHATS_POOL_MARGIN:
                break
            offset += len(page)
        missing = (pinned | named_roots) - seen
        if missing:
            found = _sessions_by_id(db, missing, persona_chat=True)
            if found is None:
                # A store that cannot read rows by id walks the rest of its pages, as before.
                return rows + self._remaining_pool(db, offset + page_size, page_size, seen)
            rows.extend(found)
            # A bound chat of another source: the projection the broad pool gave it (no children).
            rest = missing - {safe_assignment_text(raw.get("id"), limit=200) for raw in found}
            if rest:
                rows.extend(_sessions_by_id(db, rest, persona_chat=False) or [])
        read_roots = {
            safe_assignment_text(raw.get("id"), limit=200)
            for raw in rows
            if safe_assignment_token(raw.get("source")) == PERSONA_CHAT_SESSION_SOURCE
            and not _model_config(raw.get("model_config")).get("mission_chat_root_id")
        }
        self.unread_roots += max(0, _persona_chat_root_count(db) - len(read_roots))
        return rows

    def _remaining_pool(self, db: Any, offset: int, page_size: int, seen: set[str]) -> list[Any]:
        rows: list[Any] = []
        while True:
            page = list_chat_sessions(
                db, source=PERSONA_CHAT_SESSION_SOURCE, limit=page_size,
                include_children=True, order_by_last_active=True, offset=offset,
            )
            rows.extend(raw for raw in page if isinstance(raw, dict) and raw.get("id") not in seen)
            if len(page) < page_size:
                break
            offset += len(page)
        rows.extend(list_chat_sessions(db, exclude_sources=["tool"], limit=max(page_size, len(self.bound_by_session), 1),
                                   include_children=False))
        return rows

    def session_candidates(self, db: Any, *, head: Any = None) -> None:
        """Candidates from one store: the process one (``head=None``) or a ``per_profile`` head.

        A session is this store's only when its instance reads from this store,
        so a head's copy is never shadowed by a leftover in the process store and
        a head never claims a process instance's row. Unmatched rows are
        accounted by the process pass only: a profile's own store holds that
        profile's non-Mission-Control sessions, which are not this projection's.
        """

        first = len(self.candidates)
        self._collect_candidates(db, head)
        # An old owner-less Lens Episode reads operator-only in the scoped filter below.
        mark_lens_episodes(db, [raw for raw, _instance, _sid in self.candidates[first:]])

    def _collect_candidates(self, db: Any, head: Any) -> None:
        for raw in self._session_pool(db) or []:
            if not isinstance(raw, dict):
                continue
            session_id = safe_assignment_text(raw.get("id"), limit=200)
            if not session_id or session_id in self.seen:
                continue
            is_source_chat = safe_assignment_token(raw.get("source")) == PERSONA_CHAT_SESSION_SOURCE
            root_meta = _model_config(raw.get("model_config")).get("mission_chat_root_id")
            root_id = safe_assignment_text(root_meta, limit=200) if root_meta else None
            if root_id and root_id != session_id:
                # Compression descendants are projected through their stable root;
                # their activity is the root's activity.
                activity = _raw_activity(raw)
                if activity and activity > self.activity_by_root.get(root_id, ""):
                    self.activity_by_root[root_id] = activity
                self.seen.add(session_id)
                continue
            # Only persona-chat sessions and sessions bound to a live instance are
            # candidates for this projection. Unrelated SessionDB sources (cron,
            # telegram, cli, scratch) can never render as chat rows — counting them
            # as no_instance_match drops floods parity with by-design noise.
            if not is_source_chat and session_id not in self.bound_by_session:
                self.seen.add(session_id)
                continue
            persisted_instance_id = persisted_persona_instance_id(raw)
            inferred_persona = _infer_persona_id(raw, session_id=session_id)
            instance = self.bound_by_session.get(session_id) or self.instances_by_id.get(
                persisted_instance_id or ""
            )
            if instance is None:
                # A saved chat whose holder was retired stays its AGENT's chat, listed under that
                # holder and flagged, never re-attributed to another live instance of the persona
                # nor dropped (owner RULED 2026-11-21: "chat history is still a thing"). Asked on a
                # head's pass too: a holder on its own ``per_profile`` head is read from that head
                # (RT-FU-A-RETIRED-HOLDERS-CHAT-IN-ITS-OWN-PROFILE-STAYS-IN-THE-CHAT-LISTS).
                # MUTATION: drop this arm and test_a_retired_holders_chat_lists_under_its_agent reddens.
                instance = self._retired_holder(session_id, persisted_instance_id)
                if instance is not None:
                    self.retired_holder_sessions.add(session_id)
            if instance is None and is_source_chat and inferred_persona:
                instance = self.instances_by_persona.get(inferred_persona)
            if (instance is None and head is not None) or (
                instance is not None and self._head_of(instance) is not head
            ):
                continue
            if self.accountant is not None:
                self.accountant.consider(1)
            if instance is None:
                self._drop_unmatched(session_id, persisted_instance_id)
                # A session id can appear in both the source and broad pools;
                # mark it seen so a drop is only accounted once.
                self.seen.add(session_id)
                continue
            self.candidates.append((raw, instance, session_id))
            self.seen.add(session_id)

    def _retired_holder(self, session_id: str, persisted_instance_id: str | None) -> Any:
        """The archive row of the retired instance holding ``session_id``, or ``None``.

        The holder is the transcript's persisted instance, else the move ledger's or the minted id's
        (``chat_session_held_by``). Asked only after the live indexes missed, against the build's
        :class:`chat_heads.RetiredHolders` (one listing, one tombstone decode per holder)."""

        from agent_runtime.agents import chat_session_held_by

        holder = persisted_instance_id or chat_session_held_by(session_id)
        if not holder or holder in self.instances_by_id:
            return None
        return self.retired.row(holder)

    def _drop_unmatched(self, session_id: str, persisted_instance_id: str | None) -> None:
        accountant = self.accountant
        if accountant is None:
            return
        # Two very different facts wear the same shape here, and only the
        # archive tells them apart: a session whose instance the operator
        # RETIRED through the first-class verb (normal lifecycle — the
        # placement ended, the chat stays inspectable) versus a binding
        # that resolves nowhere at all (lost or inconsistent data). Left
        # undifferentiated, the first grew the "projection drops" chip by
        # one on every retire, forever, and buried the second.
        #
        # The classification is declared HERE, at the emission site, per
        # ``parity.py``'s contract — a counter that special-cased the code
        # would be the stale reader-side allowlist that contract retired.
        if persisted_instance_id and persisted_instance_id in self.retired.ids():
            # By design: still nonzero on a perfectly healthy runtime,
            # purely because retiring placements is normal lifecycle.
            accountant.drop(
                "instance_retired",
                entity_id=session_id,
                detail=persisted_instance_id,
                by_design=True,
            )
        else:
            accountant.drop("no_instance_match", entity_id=session_id)

    def account_absent_store(self) -> None:
        """No chat store exists: every bound session is a typed drop, never a silent one.

        The read door no longer creates an absent store (that was a write from a
        read), so the ``session_not_in_db`` accounting a created-empty store used
        to produce is this drop instead: anomalous, one per bound session.
        """

        if self.accountant is None:
            return
        for session_id in self.bound_by_session:
            self.accountant.consider(1)
            self.accountant.drop(chat_session_db.SESSION_DB_ABSENT, entity_id=session_id)

    def bound_candidates(self, db: Any) -> None:
        # Create/open paths now persist persona chat sessions before exposing them.
        # If the active instance still points at a session that SessionDB no longer
        # knows about, treat SessionDB as authoritative: the operator may have
        # deleted that chat, and resurrecting it as an empty placeholder is worse
        # than temporarily hiding a failed write.
        for session_id, instance in self.bound_by_session.items():
            if session_id in self.seen:
                continue
            head = self._head_of(instance)
            if head is not None and head.db is None:
                # A per-profile head that refused (home gone) or holds no store:
                # typed, never read from the process store instead.
                if self.accountant is not None:
                    self.accountant.consider(1)
                    self.accountant.drop(head.unavailable, entity_id=session_id)
                continue
            raw = _get_session_row(self._db_for(instance, db), session_id)
            if raw is None:
                if self.accountant is not None:
                    # Anomalous on purpose: the instance still points at a session
                    # SessionDB no longer has. Hiding the row is correct here (this
                    # projection is READ-ONLY), but the stale binding is a real
                    # defect a write path must clear —
                    # ``repair.repair_missing_chat_session_bindings``
                    # via ``harness persona-instance reconcile``.
                    self.accountant.consider(1)
                    self.accountant.drop("session_not_in_db", entity_id=session_id)
                continue
            self.candidates.append((raw, instance, session_id))
            self.seen.add(session_id)
            if self.accountant is not None:
                self.accountant.consider(1)

    def activity_key(self, candidate: Candidate) -> tuple[bool, str, tuple[bool, str, str]]:
        """The bound's rank: pinned first, then freshest activity, then creation order.

        Pinned is an instance's bound chat (its ``default_chat_session_id``): the
        chat an operator channel renders is never omitted,
        however idle (live 2026-10-05: the ``personainst_base`` and
        ``personainst_backend_dev`` bound chats ranked 67th and 100th of 100 by
        activity). Activity is the freshest of the row's own ``last_active`` /
        ``ended_at`` / ``started_at`` and its compression descendants'.
        """

        raw, _instance, session_id = candidate
        # MUTATION: drop ``or session_id in self.pinned_session_ids`` and the two live-chat pin
        # tests redden (the bound-chat pin is test_every_instances_bound_chat_stays_in_the_frame).
        pinned = session_id in self.bound_by_session or session_id in self.pinned_session_ids
        activity = max(_raw_activity(raw) or "", self.activity_by_root.get(session_id, ""))
        return (pinned, activity, _persona_chat_candidate_sort_key(candidate))

    def rows(self, db: Any) -> list[dict[str, Any]]:
        candidates = self.candidates
        if self.reader is not None:
            # MUTATION: drop this and test_an_agent_reads_its_accounts_chats_alone's harness_query names the other's chat.
            readable = self.reader.readable(item[2] for item in candidates)
            candidates = [item for item in candidates if item[2] in readable]
        if self.client_scope is not None:
            # Decide admission on the original metadata before either the bound or the wire projection.
            candidates = [item for item in candidates if owner_admits(session_client_scope(item[0]), self.client_scope)]
        if self.only_instance_ids is not None:
            candidates = [
                candidate
                for candidate in candidates
                if safe_assignment_text(getattr(candidate[1], "id", None), limit=160)
                in self.only_instance_ids
            ]
        # WHICH rows are kept is decided by activity (``activity_key``): an old
        # chat in use must never be omitted for a newer idle one. The ORDER they
        # are emitted in stays creation order — the directory contract: continuing
        # an older chat never moves it above a conversation created later. Resolve
        # every eligible row first, rank, truncate, then re-sort the kept slice.
        # Session id is the deterministic tie-breaker in both keys. Candidate
        # fields are the same fields ``chat_history_row`` projects, so hydration is
        # bounded to the visible slice.
        candidates.sort(key=self.activity_key, reverse=True)
        kept = max(0, self.limit)
        if self.keep_every_pin:
            # Pins rank first, so the kept prefix is every pin and ``limit`` chats after them.
            # MUTATION: drop this widening and test_every_instances_bound_chat_stays_in_the_frame reddens.
            kept += sum(1 for candidate in candidates if self.activity_key(candidate)[0])
        visible_candidates = sorted(
            candidates[:kept],
            key=_persona_chat_candidate_sort_key,
            reverse=True,
        )
        if self.omitted_session_ids is not None:
            self.omitted_session_ids.update(
                session_id
                for _raw, _instance, session_id in candidates[len(visible_candidates):]
                if session_id
            )
        if self.omitted_ranked is not None:
            self.omitted_ranked.extend(
                session_id
                for _raw, _instance, session_id in candidates[len(visible_candidates):]
                if session_id
            )
        if self.only_session_ids is not None:
            # AFTER the truncation and the omitted fill: the bound is decided
            # over every candidate, so the narrowed answer is the full one's.
            visible_candidates = [
                candidate
                for candidate in visible_candidates
                if candidate[2] in self.only_session_ids
            ]
        visible: list[dict[str, Any]] = []
        for raw, instance, session_id in visible_candidates:
            row = chat_history_row(
                raw,
                persona_id=instance.persona_id,
                instance_id=instance.id,
                session_id=session_id,
                session_db=self._db_for(instance, db),
                message_tail=self.message_tail,
                transcript=self.transcript,
            )
            if session_id in self.retired_holder_sessions:
                # The holder is retired: the row is its agent's saved chat. Opening it is
                # ``runtime.persona.instance.open_chat`` with ``move: true`` onto a live instance.
                row["holder_retired"] = True
            visible.append(row)
        if self.accountant is not None:
            self.accountant.include(len(visible))
            omitted = len(candidates) - len(visible) + self.unread_roots
            if omitted > 0:
                # Deliberate bound: the directory keeps the ``limit`` most active rows
                # (bound chats pinned) and every omitted row stays fetchable per-session.
                # A busy runtime drops here on EVERY build — steady state, not a
                # symptom — so it is declared by-design; a reader that counts it as
                # an anomaly pins its health pill amber forever.
                self.accountant.drop("limit", count=omitted, by_design=True)
                self.accountant.mark_truncated()
        return visible


def _raw_activity(raw: dict[str, Any]) -> str | None:
    """A pool row's freshest activity as ISO ``Z``: ``last_active``, else ``ended_at``, else ``started_at``."""

    return iso_timestamp(raw.get("last_active") or raw.get("ended_at") or raw.get("started_at"))


def _sessions_by_id(db: Any, session_ids: Iterable[str], *, persona_chat: bool) -> list[dict[str, Any]] | None:
    """``session_ids``' rows as the two pools gave them: persona chats with their children's projection,
    any other source (a bound chat) projected to its compression tip; ``None`` when ``db`` cannot say."""

    wanted = sorted(item for item in session_ids if item)
    if not wanted:
        return []
    rows = _session_rows_by_id(db, wanted, project_tips=not persona_chat)
    if rows is None:
        return None
    if persona_chat:
        return [row for row in rows if safe_assignment_token(row.get("source")) == PERSONA_CHAT_SESSION_SOURCE]
    return [row for row in rows if safe_assignment_token(row.get("source")) != "tool"]


def _persona_chat_root_count(db: Any) -> int:
    """How many persona-chat roots the store holds: one ``COUNT(*)``, 0 when it cannot say."""

    try:
        from persistence.conversation.sessions import SessionCountQuery

        return db.sessions.count_sessions(SessionCountQuery(
            sources=(PERSONA_CHAT_SESSION_SOURCE,), include_archived=True, exclude_children=True))
    except Exception:
        return 0
