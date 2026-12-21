"""The row and source shape every lane emits: bounded operator text, the ISO
stamps, progress, the row, the preview, the source entry and the per-lane cap."""

from __future__ import annotations

import sys
from datetime import datetime, timezone, UTC
from typing import Any

from agent_runtime.vocabulary import ProjectionAccountant
from agent_runtime.vocabulary import TEXT_SECRET_ASSIGNMENT_RE

from agent_runtime.running_work.running.vocabulary import LANE_DURABLE, LANE_LIVE, SOURCE_OK, SOURCE_UNAVAILABLE, STALLING_FRACTION, STATUS_RUNNING, STATUS_STALLED, STATUS_STALLING, TAIL_PREVIEW_LIMIT, _FALLBACK_STALE_IDLE_SECONDS, _FALLBACK_STALE_IN_TOOL_SECONDS, _MAX_ROWS_PER_SOURCE

__layer__ = "policy"


def bounded_operator_text(value: Any, *, limit: int) -> str:
    """Whitespace-collapsed, secret-masked, length-bounded operator text.

    Mirrors ``snapshot._safe_text``'s ruling: repo paths are the CONTENT on an
    operator console, not a leak, so only secret-shaped assignments are masked —
    and they are masked in place rather than dropping the whole string.
    """

    if value is None:
        return ""
    text = " ".join(str(value).split())
    if not text:
        return ""
    text = TEXT_SECRET_ASSIGNMENT_RE.sub(lambda m: f"{m.group(1)}: [redacted]", text)
    if len(text) > limit:
        return text[: max(0, limit - 1)] + "…"
    return text


def _iso(epoch: Any) -> str:
    """UTC ISO-8601 for an epoch-seconds value; empty string when unusable."""

    try:
        seconds = float(epoch)
    except (TypeError, ValueError):
        return ""
    if seconds <= 0:
        return ""
    try:
        return datetime.fromtimestamp(seconds, UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return ""


def _iso_from_naive_local(text: Any) -> str:
    """UTC ISO-8601 for the naive LOCAL stamp the process registry emits.

    ``process_registry.list_sessions`` formats ``started_at`` with
    ``time.localtime`` and no offset, so the string is unanchored: two rows on
    one wire would carry stamps in different frames of reference depending on
    which lane produced them, and any consumer parsing them (the launcher's
    elapsed clock, this module's own ``--issued-at`` replay guard) would be off
    by the machine's UTC offset without anything looking wrong.

    Normalizing HERE rather than in ``process_registry`` is deliberate: that
    function has other consumers (the ``process`` tool's ``list`` action, the
    goal-loop judge) whose displayed output would change under them. The
    projection is the boundary that publishes a wire contract, so the
    projection is where the stamp gets anchored.

    Already-anchored input is passed through, and anything unparseable is
    returned empty rather than guessed at.
    """

    raw = str(text or "").strip()
    if not raw:
        return ""
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return ""
    if parsed.tzinfo is None:
        # `astimezone()` on a naive datetime interprets it as local time, which
        # is exactly what `time.localtime` produced.
        parsed = parsed.astimezone()
    return parsed.astimezone(UTC).isoformat()


def elapsed_seconds(started_epoch: float | None, *, now: float) -> int:
    if started_epoch is None:
        return 0
    return int(max(0.0, now - started_epoch))


def _module(name: str):
    """The already-imported module, or None.

    Deliberately ``sys.modules.get`` and never ``importlib.import_module``: a
    read-only projection must not pay an import cost — or, for
    ``terminal_backends.process_registry``, construct a tool singleton — as a side effect of
    being asked a question.

    Residency is a NECESSARY condition for a live answer, never a sufficient
    one: see the module docstring. Callers must prove ownership separately.
    """

    return sys.modules.get(name)


def _stale_thresholds() -> tuple[float, float]:
    """``(idle, in_tool)`` stale seconds, read from the ONE authority that owns them.

    ``agent.subagents.background`` defines these for its own stale monitor. Reading
    them off the resident module keeps this projection's staleness verdict
    identical to the monitor's instead of standing up a second set of numbers
    that could silently drift apart.
    """

    mod = _module("agent.subagents.background")
    if mod is None:
        return _FALLBACK_STALE_IDLE_SECONDS, _FALLBACK_STALE_IN_TOOL_SECONDS
    return (
        float(getattr(mod, "_STALE_IDLE_SECONDS", _FALLBACK_STALE_IDLE_SECONDS)),
        float(getattr(mod, "_STALE_IN_TOOL_SECONDS", _FALLBACK_STALE_IN_TOOL_SECONDS)),
    )


def stall_verdict(quiet: float | None, *, in_tool: bool) -> str:
    """``running`` / ``stalling`` / ``stalled`` on the delegation monitor's thresholds (one authority)."""

    if quiet is None:
        return STATUS_RUNNING
    idle_stale, in_tool_stale = _stale_thresholds()
    threshold = in_tool_stale if in_tool else idle_stale
    if quiet >= threshold:
        return STATUS_STALLED
    if quiet >= threshold * STALLING_FRACTION:
        return STATUS_STALLING
    return STATUS_RUNNING


def _progress(
    *,
    api_calls: Any = None,
    in_tool: Any = None,
    seconds_since_progress: Any = None,
    available: bool,
) -> dict[str, Any]:
    """The row's progress block.

    ``available: False`` emits explicit nulls plus ``source: "unavailable"``
    rather than zeros — a zero here reads as "idle right now", which is a
    different (and unproven) claim from "this lane cannot see progress".
    """

    if not available:
        return {
            "api_calls": None,
            "in_tool": None,
            "seconds_since_progress": None,
            "source": SOURCE_UNAVAILABLE,
        }
    return {
        "api_calls": int(api_calls) if isinstance(api_calls, (int, float)) else None,
        "in_tool": in_tool if isinstance(in_tool, str) and in_tool else bool(in_tool) if in_tool is not None else None,
        "seconds_since_progress": (
            round(float(seconds_since_progress), 1)
            if isinstance(seconds_since_progress, (int, float))
            else None
        ),
        "source": SOURCE_OK,
    }


def work_id_of(kind: str, stable_id: str) -> str:
    """A row's ``work_id``: the one derivation every lane and every presence
    event (``process_presence``) names a row by."""

    return f"{kind}:{stable_id}"


def work_row(
    *,
    kind: str,
    stable_id: str,
    label: str,
    status: str,
    source_lane: str,
    command: str = "",
    pid: Any = None,
    pid_verified: bool = False,
    persona_id: str = "",
    persona_instance_id: str = "",
    session_id: str = "",
    started_at: str = "",
    elapsed_seconds: int = 0,
    progress: dict[str, Any] | None = None,
    tail_preview: str = "",
    cancellable: bool = False,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One row. ``extra`` is a lane's own ADDITIVE keys (RW1/RW2: a chat turn's
    ``title`` / ``current_tool``, a tool call's ``parent_work_id`` …); it can
    never replace a shared key, so every row keeps the one shape consumers read."""

    row = {
        "work_id": work_id_of(kind, stable_id),
        "kind": kind,
        "label": label,
        "command": command,
        "pid": int(pid) if isinstance(pid, int) or (isinstance(pid, str) and pid.isdigit()) else None,
        "pid_verified": bool(pid_verified),
        "owner": {
            "persona_id": persona_id or None,
            "persona_instance_id": persona_instance_id or None,
            "session_id": session_id or None,
        },
        "status": status,
        "started_at": started_at,
        "elapsed_seconds": int(max(0, elapsed_seconds)),
        "progress": progress if progress is not None else _progress(available=False),
        "tail_preview": tail_preview,
        "source_lane": source_lane,
        "cancellable": bool(cancellable),
    }
    for key, value in (extra or {}).items():
        if key in row:
            raise ValueError(f"extra key {key!r} would replace a shared row key")
        row[key] = value
    return row


def _preview(text: Any, accountant: ProjectionAccountant | None) -> str:
    """Bounded, secret-masked inline preview; truncation declared by design."""

    raw = str(text or "")
    if not raw:
        return ""
    stripped = _strip_ansi(raw)
    bounded = bounded_operator_text(stripped, limit=TAIL_PREVIEW_LIMIT)
    if accountant is not None and len(" ".join(stripped.split())) > TAIL_PREVIEW_LIMIT:
        accountant.drop(
            "tail_truncated",
            detail=f"preview bounded to {TAIL_PREVIEW_LIMIT} chars",
            by_design=True,
        )
    return bounded


def _strip_ansi(text: str) -> str:
    """ANSI-strip through the repo's one implementation when it is resident.

    Terminal output previews come from a PTY, so escape sequences are the norm
    rather than the exception. The stripper lives beside the process registry;
    when that tree is not loaded (durable lane) the checkpoint carries no output
    anyway, so the untouched text is returned rather than importing a tool
    module into a projection.
    """

    try:
        from utils.text import strip_ansi
    except Exception:
        return text
    try:
        return strip_ansi(text)
    except Exception:
        return text


def _source(
    status: str,
    *,
    lane: str = "",
    reason: str = "",
    detail: str = "",
    live_enrichment_error: str = "",
) -> dict[str, Any]:
    """One lane's CONTRACT health entry. Ambient facts do not belong here.

    ``detail`` is reserved for the bounded machine token an UNAVAILABLE lane
    attaches (an exception class name) — never prose, and never anything the
    filesystem or the environment decides. Machine-local context rides
    :func:`_ambient_context` instead, where no consumer is asked to parse it
    back out of a sentence.

    ``live_enrichment_error`` is the typed counterpart of the old
    ``"; live enrichment failed: TypeError"`` suffix: a lane whose durable
    answer stands but whose live enrichment raised is still ``ok``, and the
    reader must be able to see the difference without sentence-matching.
    """

    entry: dict[str, Any] = {"status": status}
    if lane:
        entry["lane"] = lane
    if reason:
        entry["reason"] = reason
    if detail:
        entry["detail"] = bounded_operator_text(detail, limit=240)
    if live_enrichment_error:
        entry["live_enrichment_error"] = bounded_operator_text(live_enrichment_error, limit=80)
    return entry


def _store_unreadable(exc: BaseException) -> dict[str, Any]:
    return _source(
        SOURCE_UNAVAILABLE,
        lane=LANE_DURABLE,
        reason="store_unreadable",
        detail=type(exc).__name__,
    )


def _cap(
    rows: list[dict[str, Any]],
    *,
    source: str,
    accountant: ProjectionAccountant | None,
) -> list[dict[str, Any]]:
    if len(rows) <= _MAX_ROWS_PER_SOURCE:
        return rows
    if accountant is not None:
        accountant.drop(
            "lane_capped",
            count=len(rows) - _MAX_ROWS_PER_SOURCE,
            entity_id=source,
            detail=f"{source} lane bounded to {_MAX_ROWS_PER_SOURCE} rows",
            by_design=True,
        )
        accountant.mark_truncated()
    return rows[:_MAX_ROWS_PER_SOURCE]


class LanePass:
    """One lane's pass over its sources — the bookkeeping every collector repeats.

    Holds the build's clock and accountant and the build-scoped owner memo
    (``ownership._owner_of`` says why it is never module-side), and ends a lane
    the one way every lane ends: :meth:`finish` sorts, caps and counts what ships.
    A lane subclass names its phases (``read_durable`` → rows → ``enrich_live`` →
    ``finish``); the durable-backed lanes share those names because they are the
    same shape — see the package docstring's "Durable-first".
    """

    kind = ""

    def __init__(
        self, *, now: float, accountant: ProjectionAccountant | None, kind: str = ""
    ) -> None:
        self.now = now
        self.accountant = accountant
        self.owners: dict[str, tuple[str, str]] = {}
        if kind:
            self.kind = kind

    def consider(self) -> None:
        if self.accountant is not None:
            self.accountant.consider()

    def drop(self, reason: str, **fields: Any) -> None:
        if self.accountant is not None:
            self.accountant.drop(reason, **fields)

    def finish(self, rows: list[dict[str, Any]], *, ordered: bool = True) -> list[dict[str, Any]]:
        if ordered:
            rows = sorted(rows, key=lambda item: (item.get("started_at") or "", item["work_id"]))
        capped = _cap(rows, source=self.kind, accountant=self.accountant)
        if self.accountant is not None:
            # Count what actually ships. Including pre-cap would report rows the
            # frame does not carry, and `considered - dropped` would stop reconciling.
            self.accountant.include(len(capped))
        return capped


class DurableLiveLane(LanePass):
    """The terminal and delegation lanes' shared shape: ``rows`` by ``work_id`` from the durable
    store, enriched from ``live_module``'s records (``live_records`` -> ``live_row``); a non-empty
    live read makes the lane ``live`` (rows prove ownership, residency does not)."""

    live_module = ""

    def __init__(self, *, now: float, accountant: ProjectionAccountant | None) -> None:
        super().__init__(now=now, accountant=accountant)
        self.rows: dict[str, dict[str, Any]] = {}
        self.lane = LANE_DURABLE
        self.live_error = ""

    def enrich_live(self) -> None:
        mod = _module(self.live_module)
        if mod is None:
            return
        try:
            records = self.live_records(mod)
            if records:
                self.lane = LANE_LIVE
            for record in records:
                self.live_row(record)
        except Exception as exc:
            self.live_error = type(exc).__name__

    def collected(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        return (
            self.finish(list(self.rows.values())),
            _source(SOURCE_OK, lane=self.lane, live_enrichment_error=self.live_error),
        )
