"""The chat scope's types: where a chat head came from, an instance record's head, a mismatch, the resolved scope.

Separate because every reader of a scope needs these values and none of the
resolution: :mod:`agent_runtime.chats.sessions.chat_session_scope` builds them
(its docstring is the ladder), :mod:`agent_runtime.chats.sessions.chat_session_db`
opens the store one names.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

__layer__ = "models"

__all__ = [
    "CHAT_HEAD_MISSING",
    "CHAT_SESSION_DB_FILENAME",
    "ChatHeadSource",
    "ChatScopeMismatch",
    "ChatSessionScope",
    "InstanceChatHead",
    "InstanceChatHeadStatus",
]

#: The typed refusal a ``per_profile`` record whose home no longer exists
#: answers (plan §7.2 decision 4) — never a fallback to the process head.
CHAT_HEAD_MISSING = "chat_head_missing"

CHAT_SESSION_DB_FILENAME = "state.db"


class ChatHeadSource(str, Enum):
    """Where the resolved chat head home came from. Ordered strongest-first."""

    RELAY_CONTEXT = "relay_context"
    ENV_HEAD_HOME = "env_head_home"
    INSTANCE_RECORDED = "instance_recorded"
    SHARED_ROOT_POINTER = "shared_root_pointer"
    CONFIG_DECLARED = "config_declared"
    AMBIENT_HOME = "ambient_home"


_EXPLICIT_SOURCES = frozenset(
    {ChatHeadSource.RELAY_CONTEXT, ChatHeadSource.ENV_HEAD_HOME}
)


class InstanceChatHeadStatus(str, Enum):
    """Every answer the per-conversation instance-record lookup can give.

    Modeled as an enum rather than ``Path | None`` because three distinct
    kinds of "no head" exist and only conflating them reproduces the silent
    classes this module retires: a lookup that could not run says nothing
    about the record, and an absent record says nothing about the store.
    """

    #: The instance bound to this session records a chat head home.
    RECORDED = "recorded"
    #: The instance records a head home whose directory no longer exists.
    #: Honoring it would strand the conversation in a directory nothing
    #: writes (the stale-pointer posture, mirrored); it falls through like
    #: an absent record, but says so under its own name.
    RECORDED_HOME_MISSING = "recorded_home_missing"
    #: The instance exists but carries no stamp — a row predating the stamp,
    #: or one whose every bind ran under a degraded ambient scope. NOT a
    #: mismatch; falls through to the pointer exactly as before the rung.
    UNRECORDED = "unrecorded"
    #: No persona instance binds this session id (child/unbound sessions).
    NO_INSTANCE = "no_instance"
    #: The persona-instance store could not be read from this process
    #: (unresolvable store root, IO failure). Says nothing about the record.
    UNRESOLVABLE = "unresolvable"


@dataclass(frozen=True, slots=True)
class InstanceChatHead:
    """The per-conversation instance-record lookup result, typed."""

    status: InstanceChatHeadStatus
    head_home: Path | None = None
    instance_id: str | None = None
    #: The record's ``chat_head_kind`` as stored; ``None`` reads as process.
    head_kind: str | None = None

    @property
    def recorded(self) -> bool:
        return self.status is InstanceChatHeadStatus.RECORDED

    @property
    def per_profile(self) -> bool:
        """Was the home stamped by the per-profile derivation (outranks the env)?"""

        from agent_runtime.vocabulary import CHAT_HEAD_KIND_PER_PROFILE

        return self.head_kind == CHAT_HEAD_KIND_PER_PROFILE

    def payload(self) -> dict[str, Any]:
        block: dict[str, Any] = {"status": self.status.value}
        if self.head_home is not None:
            block["head_home"] = str(self.head_home)
        if self.instance_id:
            block["instance_id"] = self.instance_id
        if self.head_kind:
            block["head_kind"] = self.head_kind
        return block


@dataclass(frozen=True, slots=True)
class ChatScopeMismatch:
    """Two AUTHORITIES disagree about where this conversation lives.

    ``recorded_head`` is what the persona instance stamped at bind/turn time;
    ``resolved_head`` is what the disagreeing rung (explicit env/relay above,
    or the shared-root pointer below) names. Neither side is silently
    preferred: a read that would serve data from either store surfaces this
    instead, because one of them is the wrong store and a wrong store answers
    with a well-formed empty page.
    """

    recorded_head: Path
    resolved_head: Path
    resolved_source: ChatHeadSource

    def payload(self) -> dict[str, Any]:
        return {
            "recorded_head": str(self.recorded_head),
            "resolved_head": str(self.resolved_head),
            "resolved_source": self.resolved_source.value,
        }


@dataclass(frozen=True, slots=True)
class ChatSessionScope:
    """The resolved chat-database scope for this process/context.

    ``instance_head`` / ``mismatch`` are populated only when the caller named a
    ``session_id`` (per-conversation resolution); ``None`` means the lookup was
    not performed, which is different from the lookup finding nothing.
    """

    head_home: Path
    source: ChatHeadSource
    instance_head: InstanceChatHead | None = None
    mismatch: ChatScopeMismatch | None = None
    #: The ``CONFIG_DECLARED`` value that LOST to the rung above it, when one
    #: existed. ``None`` means no declaration answered (or the declaration is
    #: itself the winning rung, where ``head_home`` already carries it).
    #:
    #: Why it rides here at all: the two recorded authorities drift apart BY
    #: DESIGN — the shared-root pointer is rewritten on every explicitly-headed
    #: serve boot, the config declaration is write-once — and the
    #: :class:`ChatScopeMismatch` machinery models only instance-record vs
    #: resolving rung, so a declaration naming a DIFFERENT directory than the
    #: winning pointer was compared against nothing and reported nowhere. This
    #: does not change which rung wins (the pointer still does, and should:
    #: it is the fresher fact). It makes the divergence visible in
    #: ``harness status --json``'s ``chat_scope`` block, so an operator whose
    #: machine declaration has gone stale can SEE that rather than discover it
    #: the day the pointer stops answering and every read silently moves.
    declared_head_home: Path | None = None
    #: A typed reason NO store may be opened for this scope — today only
    #: :data:`CHAT_HEAD_MISSING`. ``head_home`` then names the missing home, so
    #: the refusal says where the conversation was recorded, and
    #: :func:`open_chat_session_db` answers ``None`` for it.
    refusal: str | None = None

    @property
    def db_path(self) -> Path:
        return self.head_home / CHAT_SESSION_DB_FILENAME

    @property
    def declaration_diverges(self) -> bool:
        """Does the losing config declaration name a DIFFERENT directory?

        False when there is no losing declaration to compare — absence is not
        divergence, exactly as it is not a mismatch one rung up.
        """

        return self.declared_head_home is not None and not same_path(
            self.declared_head_home, self.head_home
        )

    @property
    def explicitly_named(self) -> bool:
        """True when THIS process named the head (relay context or env).

        The destructive binding-repair lane requires this: a recorded pointer
        or instance record is good enough to read or mint a transcript, never
        good enough to clear a live binding.
        """

        return self.source in _EXPLICIT_SOURCES

    @property
    def authoritative(self) -> bool:
        """True when SOME authority named this head — i.e. not the degraded
        ambient fallback."""

        return self.source is not ChatHeadSource.AMBIENT_HOME

    @property
    def per_profile(self) -> bool:
        """Did a ``per_profile`` instance record answer (its own home, or its refusal)?

        The one question a per-conversation writer asks: when False the scope is
        the PROCESS answer and the writer takes the process acquisition, so a
        site that moved to the instance door is byte-identical to the process
        one until a record is stamped ``per_profile`` (plan §7.2 decision 9).
        """

        return (
            self.source is ChatHeadSource.INSTANCE_RECORDED
            and self.instance_head is not None
            and self.instance_head.per_profile
        )

    def payload(self) -> dict[str, Any]:
        """Stable, machine-readable scope block for ``--json`` envelopes."""

        block: dict[str, Any] = {
            "head_home": str(self.head_home),
            "db_path": str(self.db_path),
            "source": self.source.value,
            "authoritative": self.authoritative,
            "explicitly_named": self.explicitly_named,
        }
        if self.instance_head is not None:
            block["instance_head"] = self.instance_head.payload()
        if self.mismatch is not None:
            block["mismatch"] = self.mismatch.payload()
        if self.refusal is not None:
            block["refusal"] = self.refusal
        if self.declared_head_home is not None:
            # Both fields or neither: a bare ``declaration_diverges: false``
            # would be unreadable without the value it was compared against.
            block["declared_head_home"] = str(self.declared_head_home)
            block["declaration_diverges"] = self.declaration_diverges
        return block


def same_path(left: Path, right: Path) -> bool:
    return left == right or _normalized(left) == _normalized(right)


def without_path(paths: Iterable[Path], left_out: Path) -> Iterator[Path]:
    """*paths* but the one that is *left_out*, which is looked up once for all of them."""

    left = _normalized(left_out)
    return (path for path in paths if _normalized(path) != left)


def _normalized(path: Path) -> str:
    try:
        return str(path.resolve(strict=False)).casefold()
    except OSError:  # pragma: no cover - defensive
        return str(path.absolute()).casefold()
