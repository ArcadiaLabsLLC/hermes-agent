"""``_parity_warnings`` — the frame's parity warnings, the restamp epsilon, the
redaction observation and the event-summary warnings.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone, UTC

from agent_runtime.store import event_summary_missing
from agent_runtime.vocabulary import looks_like_persona_instance_id
from agent_runtime.persona_chat_history.vocabulary import canonical_chat_persona_id
from agent_runtime.persona_instance_identity import (
    backed_persona_identity,
    classify_orphan_persona_instances,
    classify_unplaced_persona_instances,
    duplicate_persona_instance_groups,
)
from agent_runtime.vocabulary import section_rows

from agent_runtime.snapshot.boards import _board_parity_warnings
from agent_runtime.snapshot.offices import _office_parity_warnings

__layer__ = "stores"

__all__ = [
    "PARITY_WARNINGS",
    "_event_summary_warnings",
    "_parity_warnings",
    "_parse_iso_timestamp",
    "_redaction_observed",
]


def _parity_warnings(data, *, office_evidence=None, stored_instance_rows=None) -> list[dict]:
    """Snapshot-level self-checks that flag likely UI/harness divergence.

    ``office_evidence`` is the build-only archived-placement evidence
    (``OfficesProjection.archived_placement_instance_ids``); ``None`` (a caller
    that has none) silences the checks that need it, never guesses.
    ``stored_instance_rows`` is the build-only row list of EVERY stored
    persona instance, the ones the roster does not offer included
    (``roster_reach.offered``); the orphan checks read it so a hidden orphan is
    still flagged for reconcile. ``None`` reads the frame's own rows.
    """

    # Board/office warnings do not depend on the persona-instance runtime, so
    # they are computed before the runtime-disabled early return below.
    warnings: list[dict] = _board_parity_warnings(data)
    warnings.extend(_office_parity_warnings(data))
    runtime = data.get("persona_instance_runtime") or {}
    if not runtime.get("enabled"):
        warnings.append(
            {
                "code": "persona_instance_runtime_disabled",
                "detail": "persona instance runtime is off; persona_instances / chat_history / chat_trace are absent from this snapshot",
            }
        )
        return warnings

    frame = _WarningFrame(data, office_evidence=office_evidence, stored_instance_rows=stored_instance_rows)
    for _name, check in PARITY_WARNINGS:
        warnings.extend(check(frame))
    return warnings


class _WarningFrame:
    """What every parity check reads, derived once: the frame, its
    persona-instance rows, and its chat-history rows."""

    def __init__(self, data: dict, *, office_evidence=None, stored_instance_rows=None) -> None:
        self.data = data
        self.office_evidence = office_evidence
        self.instances = section_rows(data.get("persona_instances"))
        self.stored_instances = (
            self.instances
            if stored_instance_rows is None
            else [row for row in stored_instance_rows if isinstance(row, dict)]
        )
        self.chat_rows = [
            row for row in data.get("persona_chat_history") or [] if isinstance(row, dict)
        ]


def _duplicate_instance_warnings(frame: _WarningFrame) -> list[dict]:
    """Live persona-instance rows that alias to one canonical id."""

    instances, warnings = frame.instances, []
    for group in duplicate_persona_instance_groups(instances):
        warnings.append(
            {
                "code": "duplicate_persona_instance",
                "entity_id": group["canonical_id"],
                "detail": (
                    f"{len(group['instance_ids'])} live persona-instance rows alias to one canonical id; "
                    "run `harness persona-instance reconcile`"
                ),
                "instance_ids": group["instance_ids"],
            }
        )
    return warnings


def _orphan_instance_warnings(frame: _WarningFrame) -> list[dict]:
    """Instances with no backing persona/profile: prunable, or held from prune.

    Reads every stored instance, the ones the roster hides included: a hidden
    orphan is still a record reconcile must prune (RT-SNAPSHOT-ORPHAN-WARNING-TEST-RED-ON-MAIN).
    """

    data, instances, warnings = frame.data, frame.stored_instances, []
    # Orphan / held persona-instance accounting: rows whose backing persona/profile is
    # absent (or a mothballed role) project as phantom "on level" agents. Surface them
    # the same way duplicate rows are surfaced so nothing is silently dropped — the
    # reconciler prunes (archives) the prunable ones; held rows are protected and shown.
    template_names = [
        name
        for row in (data.get("available_personas") or [])
        if isinstance(row, dict)
        for name in (str((row or {}).get("hermes_profile") or "").strip(),)
        if name
    ]
    backed_ids, backed_profiles = backed_persona_identity(
        agents=data.get("agents") or [],
        profile_names=template_names,
    )
    orphan_classes = classify_orphan_persona_instances(
        instances,
        backed_persona_ids=backed_ids,
        backed_profile_names=backed_profiles,
        profile_catalog_authoritative=bool(template_names),
    )
    for entry in orphan_classes["prunable"]:
        warnings.append(
            {
                "code": "orphaned_persona_instance",
                "entity_id": entry["persona_instance_id"],
                "reason": entry["reason"],
                "detail": (
                    f"persona instance '{entry['persona_instance_id']}' has no backing persona/profile "
                    f"({entry['reason']}) and renders as a phantom agent; "
                    "run `harness persona-instance reconcile [--dry-run]`"
                ),
            }
        )
    for entry in orphan_classes["held"]:
        warnings.append(
            {
                "code": "held_orphan_persona_instance",
                "entity_id": entry["persona_instance_id"],
                "reason": entry["reason"],
                "detail": (
                    f"persona instance '{entry['persona_instance_id']}' is orphan-shaped but protected "
                    f"from prune ({entry['reason']})"
                ),
            }
        )
    return warnings


def _referential_warnings(frame: _WarningFrame) -> list[dict]:
    """Instance FKs (``spawned_by`` / ``steered_by``) and trace rows that resolve nowhere."""

    data, instances, warnings = frame.data, frame.instances, []
    instance_personas = {
        canonical_chat_persona_id(inst.get("persona_id")) for inst in instances if isinstance(inst, dict)
    }
    instance_ids = {
        str(inst.get("persona_instance_id") or inst.get("agent_profile_id") or "")
        for inst in instances
        if isinstance(inst, dict)
    }
    # Shape-valid JSON can still be referentially stale. Steering fields are
    # foreign keys into persona_instances; report every unresolved target in
    # the parity envelope so clients never have to infer corruption from a
    # missing card or a failed flow sync.
    for instance in instances:
        if not isinstance(instance, dict):
            continue
        source_id = str(
            instance.get("persona_instance_id")
            or instance.get("agent_profile_id")
            or ""
        )
        spawned_by = str(instance.get("spawned_by") or "").strip()
        if (
            spawned_by
            and looks_like_persona_instance_id(spawned_by)
            and spawned_by not in instance_ids
        ):
            warnings.append(
                {
                    "code": "fk_miss",
                    "from_entity": "persona_instance",
                    "from_id": source_id,
                    "fk_field": "spawned_by",
                    "target_entity": "persona_instances",
                    "target_id": spawned_by,
                    "detail": (
                        f"persona_instance '{source_id}' spawned_by -> "
                        f"{spawned_by} does not resolve in persona_instances; "
                        "run `harness persona-instance reconcile [--dry-run]`"
                    ),
                }
            )
        for parent_id in dict.fromkeys(instance.get("steered_by") or []):
            parent_id = str(parent_id or "").strip()
            if not parent_id or parent_id in instance_ids:
                continue
            warnings.append(
                {
                    "code": "fk_miss",
                    "from_entity": "persona_instance",
                    "from_id": source_id,
                    "fk_field": "steered_by",
                    "target_entity": "persona_instances",
                    "target_id": parent_id,
                    "detail": (
                        f"persona_instance '{source_id}' steered_by -> "
                        f"{parent_id} does not resolve in persona_instances; "
                        "run `harness persona-instance reconcile [--dry-run]`"
                    ),
                }
            )
    for row in data.get("persona_chat_trace") or []:
        if not isinstance(row, dict):
            continue
        row_persona = canonical_chat_persona_id(row.get("persona_id"))
        row_instance = str(row.get("persona_instance_id") or "")
        if row_persona not in instance_personas and row_instance not in instance_ids:
            warnings.append(
                {
                    "code": "trace_persona_not_in_instances",
                    "entity_id": row_instance or row_persona,
                    "detail": "trace row has no matching persona_instance; the launcher may orphan it",
                }
            )
    return warnings


def _chat_timestamp_warnings(frame: _WarningFrame) -> list[dict]:
    """Chat-history rows whose timestamps are not ISO-8601."""

    warnings: list[dict] = []
    chat_rows = frame.chat_rows
    for row in chat_rows:
        for field in ("created_at", "updated_at"):
            value = row.get(field)
            if value is not None and _parse_iso_timestamp(value) is None:
                warnings.append(
                    {
                        "code": "persona_chat_history.non_iso_timestamp",
                        "entity_id": row.get("session_id"),
                        "detail": f"persona_chat_history.{field} is not an ISO-8601 timestamp",
                    }
                )
                break
    return warnings


def _operator_channel_warnings(frame: _WarningFrame) -> list[dict]:
    """The Agent Console channel projection: missing, malformed, dangling FKs, and its own warnings."""

    data, instances, warnings = frame.data, frame.instances, []
    channels = data.get("operator_channels")
    if channels is None:
        warnings.append(
            {
                "code": "operator_channels_missing",
                "detail": "persona runtime is enabled but the Agent Console channel projection is absent",
            }
        )
    elif not isinstance(channels, dict):
        # S4: operator_channels is now an id-keyed map (channel_id -> row).
        warnings.append(
            {
                "code": "operator_channels_invalid",
                "detail": "operator_channels must be an id-keyed map; Launcher Agent Console cannot render this snapshot",
            }
        )
    else:
        # S4 (delete derived copies -> FK-miss reports): each operator channel
        # carries FK ids into the owner entities (persona_instances) rather than
        # restating them. A ``persona_instance_id`` that does not resolve in the
        # keyed persona_instances map is a typed, resolvable pointer miss — not a
        # cross-projection "contract error" reconciling two copies of a fact.
        # Archived channels reference archived (frame-evicted) instances by
        # design, so they are exempt from the live-roster FK check.
        live_instance_ids = {
            str(row.get("persona_instance_id") or "")
            for row in instances
            if isinstance(row, dict) and row.get("persona_instance_id")
        }
        for channel in section_rows(channels):
            if not isinstance(channel, dict):
                continue
            fk_target = str(channel.get("persona_instance_id") or "").strip()
            if (
                fk_target
                and str(channel.get("state") or "") != "archived"
                and fk_target not in live_instance_ids
            ):
                warnings.append(
                    {
                        "code": "fk_miss",
                        "from_entity": "operator_channel",
                        "from_id": channel.get("channel_id"),
                        "fk_field": "persona_instance_id",
                        "target_entity": "persona_instances",
                        "target_id": fk_target,
                        "detail": (
                            f"operator_channel '{channel.get('channel_id')}' "
                            f"persona_instance_id -> {fk_target} does not resolve in "
                            "persona_instances"
                        ),
                    }
                )
            for warning in channel.get("warnings") or []:
                if not isinstance(warning, dict):
                    continue
                code = str(warning.get("code") or "operator_channel_warning")
                warnings.append(
                    {
                        "code": f"operator_channel.{code}",
                        "entity_id": channel.get("channel_id"),
                        "detail": warning.get("detail") or "operator channel projection warning",
                    }
                )

    # B5 (2026-07-31): two more warnings stood here — ``open_tasks_without_task_rows``
    # (keyed on ``summary.open_tasks``) and ``open_incident_budget_exceeded``
    # (keyed on ``summary.open_incidents``, gated by the
    # ``open_incident_warning_threshold`` config knob). Neither key has existed
    # on ``summary`` since the mission-row removal (S9/contract 45) reduced the
    # block to ``persona_instances``, so both branches were unreachable by
    # construction: an operator tuning the threshold was tuning nothing, and the
    # Launcher's ``open_incident_budget_exceeded`` alert could never fire. The
    # config knob went with them. ``SnapshotSummary`` now declares the block's
    # field set so the next warning cannot be written against a field the
    # summary does not emit, and
    # ``tests/agent_runtime/test_parity_warning_catalog.py`` fails if any
    # warning code in this module stops being producible.
    return warnings


#: The persona-runtime parity checks, IN ORDER (the order warnings appear in the
#: frame), one row per check (rule 12). Board and office warnings run first and
#: unconditionally in :func:`_parity_warnings`; these run only when the persona
#: instance runtime is enabled. ``tests/agent_runtime/test_parity_warning_catalog.py``
#: reds when a warning code leaves.
def _unplaced_instance_warnings(frame: _WarningFrame) -> list[dict]:
    """Workspace rows whose placement left the floor: an archived actor of their
    own office was bound to them and no live actor anywhere is
    (RT-SNAPSHOT-UNPLACED-INSTANCE; the classifier the reconcile lane prunes by).

    Live placements come off the frame's office rows; archived ones off the
    build-only ``office_evidence`` (never on the wire). Says nothing when there is
    no evidence, when any workspace's archive could not be read (``None``), or
    when any office row's live list is short (truncated or unreadable) and so
    could hide the live placement that makes a row NOT a ghost.
    """

    from agent_runtime.persona_assignments import canonical_persona_instance_id

    evidence = frame.office_evidence
    if not evidence or any(value is None for value in evidence.values()):
        return []
    archived_by_ws = {str(wsid): list(values) for wsid, values in evidence.items()}
    live: set[str] = set()
    for office in section_rows(frame.data.get("offices")):
        if office.get("actors_truncated") or office.get("actors_unreadable"):
            return []
        for actor in office.get("actors") or []:
            raw = str((actor or {}).get("persona_instance_id") or "").strip()
            if raw:
                live.add(canonical_persona_instance_id(raw, persona_id=actor.get("persona_id")) or raw)
    classes = classify_unplaced_persona_instances(
        frame.instances,
        live_placement_instance_ids=live,
        archived_placement_instance_ids_by_workspace=archived_by_ws,
    )
    warnings: list[dict] = []
    for entry in classes["prunable"]:
        warnings.append(
            {
                "code": "unplaced_persona_instance",
                "entity_id": entry["persona_instance_id"],
                "reason": entry["reason"],
                "detail": (
                    f"persona instance '{entry['persona_instance_id']}' lost its office placement in "
                    f"'{entry['workspace_id']}' and is on no floor; "
                    "run `harness persona-instance reconcile [--dry-run]`"
                ),
            }
        )
    for entry in classes["held"]:
        warnings.append(
            {
                "code": "held_unplaced_persona_instance",
                "entity_id": entry["persona_instance_id"],
                "reason": entry["reason"],
                "detail": (
                    f"persona instance '{entry['persona_instance_id']}' is on no floor but protected "
                    f"from prune ({entry['reason']})"
                ),
            }
        )
    return warnings


PARITY_WARNINGS: tuple[tuple[str, Callable[[_WarningFrame], list[dict]]], ...] = (
    ("duplicate_instances", _duplicate_instance_warnings),
    ("orphan_instances", _orphan_instance_warnings),
    ("unplaced_instances", _unplaced_instance_warnings),
    ("referential", _referential_warnings),
    ("chat_timestamps", _chat_timestamp_warnings),
    ("operator_channels", _operator_channel_warnings),
)


def _parse_iso_timestamp(value) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _redaction_observed(value) -> dict[str, int]:
    counts: dict[str, int] = {}

    def visit(item) -> None:
        if isinstance(item, dict):
            marker = item.get("would_redact")
            if isinstance(marker, dict):
                for reason in marker.values():
                    key = str(reason or "unknown").strip() or "unknown"
                    counts[key] = counts.get(key, 0) + 1
            elif isinstance(marker, str) and marker.strip():
                key = marker.strip()
                counts[key] = counts.get(key, 0) + 1
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return counts


def _event_summary_warnings(events) -> list[dict]:
    warnings: list[dict] = []
    for event in events:
        try:
            missing = event_summary_missing(event)
        except Exception:
            missing = False
        if not missing:
            continue
        warnings.append(
            {
                "code": "event_summary_missing",
                "event_type": getattr(event, "type", None),
                "task_id": getattr(event, "task_id", None),
                "run_id": getattr(event, "run_id", None),
                "detail": "operator-visible event is missing a redaction-safe summary",
            }
        )
    return warnings
