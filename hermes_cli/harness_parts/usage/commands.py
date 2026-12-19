"""``hermes harness usage``: the account-usage envelope, its human render, and the verb.
"""

from __future__ import annotations

import json
from datetime import datetime, UTC

from agent_runtime.vocabulary import emit_json
from agent_runtime.vocabulary import parse_iso
from agent_runtime.install_roots import attach_root_observability

from agent_runtime.providers import (
    DEFAULT_USAGE_TIMEOUT,
    empty_usage_envelope,
    usage_envelope,
    usage_lanes_suppressed,
)

__layer__ = "lanes"
__all__ = [
    "_cmd_usage",
    "_emit_usage_json",
    "_render_account_usage_human",
]


def _render_account_usage_human(payload: dict) -> None:
    """Render the envelope as human lines, reusing the shared
    ``render_account_usage_lines`` per available lane."""
    from agent.account_usage import (
        AccountUsageSnapshot,
        AccountUsageWindow,
        render_account_usage_lines,
    )

    raw_degraded = payload.get("degraded")
    degraded = raw_degraded if isinstance(raw_degraded, dict) else {}
    active_label = payload.get("active_provider") or "(none)"
    if degraded.get("active_provider"):
        # "(none)" would be a claim about the operator's configuration; the
        # resolver never got far enough to make it.
        active_label = f"(unknown — resolution failed ({degraded['active_provider']}))"
    print(f"Active provider: {active_label}")
    lanes = payload.get("lanes") or []
    if not lanes:
        # THE claim this stage exists to fence. "no signed-in providers detected"
        # is a positive assertion about the operator's auth state, and it may be
        # printed ONLY when detection actually ran and found none. When a seam
        # that collects lanes gave way, the truth is that we do not know — so
        # state the degrade instead, naming the class.
        suppressed = usage_lanes_suppressed(payload)
        if suppressed:
            print(f"No account-usage lanes: usage lanes unavailable ({suppressed}).")
            return
        print("No account-usage lanes (no signed-in providers detected).")
        return
    for lane in lanes:
        marker = " *" if lane.get("active") else ""
        print()
        print(f"{lane.get('display_name') or lane.get('provider')}{marker}")
        if not lane.get("available"):
            failure = f" ({lane['failure']})" if lane.get("failure") else ""
            print(f"  Unavailable: {lane.get('unavailable_reason') or 'no usage data'}{failure}")
            continue
        windows = tuple(
            AccountUsageWindow(
                label=w.get("label"),
                used_percent=w.get("used_percent"),
                reset_at=parse_iso(w.get("reset_at")),
                detail=w.get("detail"),
            )
            for w in lane.get("windows") or []
        )
        snapshot = AccountUsageSnapshot(
            provider=lane.get("provider") or "",
            source=lane.get("source") or "",
            fetched_at=datetime.now(UTC),
            plan=lane.get("plan"),
            windows=windows,
            details=tuple(lane.get("details") or []),
        )
        for line in render_account_usage_lines(snapshot):
            print(f"  {line}")


def _emit_usage_json(payload: dict) -> None:
    """Print the envelope as JSON, guaranteeing the ``--json`` branch NEVER
    raises. The verb's contract is total failure isolation, but ``emit_json`` (or
    the stdout write itself) can still fail; if it does, fall back to a minimal
    always-valid empty envelope serialized with the stdlib ``json.dumps`` so the
    fallback does not depend on the possibly-broken ``emit_json``. If even that
    write fails there is nothing more we can do, so it is swallowed and the verb
    still exits 0.

    The fallback envelope carries ``degraded: {"serialize": <Class>}``: it is
    reporting zero lanes at the exact moment it knows the real payload could not
    be written, and a client cannot be asked to tell that apart from a genuinely
    idle account."""
    try:
        print(emit_json(payload))
        return
    except Exception as exc:  # named on the fallback envelope
        serialize_error: BaseException = exc
    try:
        print(json.dumps(empty_usage_envelope(("serialize", serialize_error))))
    except Exception:
        pass


def _cmd_usage(args) -> int:
    """`hermes harness usage` — the providers door's one usage envelope (``usage_envelope``, the answer
    ``runtime.provider.usage`` gives with no provider). Total failure isolation: nothing here may raise;
    worst case is a valid envelope with empty lanes."""
    only_provider = getattr(args, "provider", None)
    timeout = float(getattr(args, "timeout", DEFAULT_USAGE_TIMEOUT) or DEFAULT_USAGE_TIMEOUT)
    try:
        payload = usage_envelope(only_provider=only_provider, timeout=timeout)
    except Exception as exc:  # named on the fallback envelope
        payload = empty_usage_envelope(("build", exc))
    # Stamped on the JSON exits only, and the human render is left alone: the
    # keys it prints are its own. An account whose credentials live under a
    # different HERMES_HOME answers "zero lanes" in a perfectly well-formed
    # envelope — the incident shape this stamp exists for — and until now this
    # verb reached the gate through ``_emit_usage_json``, where a direct-call
    # scan could not see it. ``attach_root_observability`` never raises, so the
    # verb's total-isolation contract is unchanged.
    if getattr(args, "json", False):
        _emit_usage_json(attach_root_observability(payload))
        return 0
    try:
        _render_account_usage_human(payload)
    except Exception:
        # Human rendering must not crash the verb either.
        _emit_usage_json(attach_root_observability(payload))
    return 0
