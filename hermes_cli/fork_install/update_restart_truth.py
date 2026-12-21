"""An update whose gateway did not restart says so once and names the one command to run.

Fork-owned (FH-WINDOWS-UPDATE-RESTART-RECEIPT-FALSE-SUCCESS, RULED 2026-11-08). Live on Windows
2026-11-06: a managed source update exited 0 with the receipt's ``restart`` stage ``success``
while its own completion warned that ``gateway_restart`` and ``windows_resume`` did not finish
and no gateway was running. The stage is marked in ``hermes_cli/update_completion.py`` right
after the fleet restart phase, BEFORE the Windows resume and the post-restart verification can
find the gateway owed, and nothing amended it.

The owner's ruling: the update stays a success (contract C3: never a failed update, no
``partial`` outcome, no non-zero exit), but a restart that did not finish is never reported as
done. :func:`settle_owed_restart` runs once, from ``_verify_fleet_after_update`` before the
owed-restart follow-up is written: an owed gateway gets a closing ``failed`` mark on the
``restart`` stage, the receipt carries the plain words (:data:`NOT_RESTARTED`) and the one
recourse, and both are printed for the developer. Nothing retries the restart (owner 2026-12-20:
report the failed restart once).

This path is Developer-edition only (a source checkout updating itself); the packaged Eternia
Harness never self-updates, so the words and the recourse are a developer's.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

#: The receipt's plain words when the gateway did not come back.
NOT_RESTARTED = "Updated — the gateway did not restart"


def recourse_command(profile: str) -> str:
    """The exact command a developer runs to restart the gateway this update owes."""
    return "hermes gateway restart" if profile in ("", "default") else f"hermes -p {profile} gateway restart"


def _launch_profile() -> str:
    """The profile this update runs as; a home outside the profiles root is the default profile's."""
    from hermes_cli.profiles import get_active_profile_name

    name = get_active_profile_name()
    return "default" if name == "custom" else name


def settle_owed_restart(
    restart: Any,
    *,
    gateway_owed: bool,
    profile: str | None = None,
    record_stage: Callable[..., None] | None = None,
    record_fact: Callable[[str, Any], None] | None = None,
    say: Callable[[str], None] = print,
    **_owed_serves: Any,
) -> str | None:
    """Mark this run's owed restart not done before the follow-up is written; the recourse, or None.

    ``restart`` is the fleet restart outcome (``incomplete``, ``stopped_unmapped_pids``). The upstream
    fork line also passes the serves owed (``stale_serves``, ``down_serves``); the follow-up names those.
    """
    if not getattr(restart, "incomplete", False):
        return None
    if record_stage is None or record_fact is None:
        from hermes_cli import update_receipt

        record_stage = record_stage or update_receipt.record_stage
        record_fact = record_fact or update_receipt.record_fact
    if not (gateway_owed or getattr(restart, "stopped_unmapped_pids", None)):
        # Only serve/dashboard processes are owed: the follow-up names them; the stage is not done.
        record_stage("restart", "failed", owed="serve")
        return None
    command = recourse_command(_launch_profile() if profile is None else profile)
    record_stage("restart", "failed")
    record_fact("restart_summary", NOT_RESTARTED)
    record_fact("restart_recourse", command)
    say(f"  ⚠ {NOT_RESTARTED}. Run: {command}")
    return command
