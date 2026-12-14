"""HC-1/HC-2 — WHEN the fingerprint home is captured, pinned to a named instant.

WHAT THIS FILE EXISTS TO STOP
=============================

``core_cache.resolved_fingerprint_home`` is capture-once-then-frozen, and it used
to be LAZY: the capture instant was whichever build or consult happened to be
first, which is not a point in the process lifecycle at all. A persona turn
installs a context-local home override (``persona_profile_context``), so on the
losing side of that race the home a whole process fingerprints through is the
home of whatever persona was mid-turn.

That is not a hypothesis. ``reason=home_mismatch`` fired on the operator's
SINGLE-PROFILE install twice — 2026-08-21 16:04:32 and 2026-08-22 13:36 — each
time one boot, three callers, all demoted for the same reason, each followed by a
cold ~7.6s build. On a one-profile install there is no second root for two runs
to legitimately disagree about, so that reason is a producer defect and the
runtime's own census rule (MC-2) already says so.

Its sibling file ``test_core_cache_home_closure.py`` pins WHICH home the closure
resolves through once captured, and the residual it names in
``test_a_capture_taken_during_a_persona_scope_pins_that_scopes_home`` is exactly
the state this file narrows: a process that declares a boot instant no longer has
a first-use race to lose.

WHAT MAKES THESE NON-VACUOUS
============================

The mutant is a test that "proves" the capture happened by asking a function
whose answer is "it has now" — every observation below goes through
``fingerprint_home_capture()``, which reports the capture WITHOUT taking one, and
the serve cases assert the state at TWO instants (as the ``booting`` frame is
written, and as ``ready`` is) so the capture is pinned BETWEEN them rather than
merely "sometime during boot". A capture that drifted to first-use would still
satisfy a one-sided "it is captured by the end of boot" assertion, because the
boot's own store reads would have taken it.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

from agent_runtime import core_cache
from tests._downstream import _seams


def _warnings(caplog) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith(
            f"snapshot_core_cache {core_cache.RECEIPT_FINGERPRINT_HOME_LAZY_CAPTURE}"
        )
    ]


def _fields(line: str) -> set[str]:
    """The line's whitespace-separated ``key=value`` fields.

    Fields, not substrings — the same rule the demote pins use, and for the same
    reason: ``site=serve_loop_typo`` still contains ``site=serve_loop``.
    """

    return set(line.split())


# --------------------------------------------------------------------------- #
# 0. Anti-vacuity — the lazy branch is REACHABLE, and it is loud
# --------------------------------------------------------------------------- #
def test_a_lazy_capture_in_a_process_that_declared_an_instant_says_so(caplog):
    """Everything below asserts an ABSENCE (no lazy receipt during boot). This
    case is what makes that absence evidence: the receipt fires, on this logger,
    with this family and this token, whenever a declared instant is skipped."""

    core_cache.declare_fingerprint_home_boot_site("probe:declared_but_never_captured")

    with caplog.at_level(logging.WARNING, logger="agent_runtime.core_cache"):
        core_cache.resolved_fingerprint_home()

    lines = _warnings(caplog)
    assert len(lines) == 1, lines
    fields = _fields(lines[0])
    assert "site=probe:declared_but_never_captured" in fields, lines[0]
    assert any(field.startswith("home=") for field in fields), lines[0]
    assert any(
        field in ("authoritative=true", "authoritative=false") for field in fields
    ), lines[0]
    assert _seams.fingerprint_home_capture().eager is False


def test_a_process_that_declared_nothing_is_not_accused_of_anything(caplog):
    """An ordinary short-lived caller has no boot sequence and no instant to
    miss. If the receipt fired for it, every tool invocation in the fleet would
    report the defect and the count would mean nothing."""

    with caplog.at_level(logging.WARNING, logger="agent_runtime.core_cache"):
        core_cache.resolved_fingerprint_home()

    assert _warnings(caplog) == []


def test_the_eager_capture_is_what_silences_it(caplog):
    """The pair to case 0, so the receipt is driven to BOTH states: a constant
    ``warning()`` and a constant ``pass`` each satisfy exactly one of them."""

    core_cache.declare_fingerprint_home_boot_site("probe:declared_and_captured")
    core_cache.capture_fingerprint_home()

    with caplog.at_level(logging.WARNING, logger="agent_runtime.core_cache"):
        core_cache.resolved_fingerprint_home()

    assert _warnings(caplog) == []
    state = _seams.fingerprint_home_capture()
    assert state.eager is True
    assert state.boot_site == "probe:declared_and_captured"


# --------------------------------------------------------------------------- #
# 2. The one-shot CLI captures at command dispatch, same rule
# --------------------------------------------------------------------------- #
def test_the_cli_harness_dispatch_captures_before_the_command_runs():
    """A one-shot CLI is not exempt: ``hermes harness chat send`` runs a persona
    turn inside ``persona_profile_context``, and a first fingerprint taken in
    there writes a sidecar the NEXT boot demotes. The capture is taken at command
    dispatch, before the handler."""

    from agent_runtime.core_cache.home import (
        FINGERPRINT_HOME_CLI_BOOT_SITE,
        capture_for_harness_command,
    )

    capture_for_harness_command(SimpleNamespace(command="harness"))

    state = _seams.fingerprint_home_capture()
    assert state.home is not None and state.eager is True, state
    assert state.boot_site == FINGERPRINT_HOME_CLI_BOOT_SITE, state


def test_a_command_that_cannot_reach_this_lane_pays_nothing_for_it():
    """The fork is scoped on evidence: ``core_cache`` is imported by the harness
    modules and by nothing else under ``hermes_cli``. Every other command would
    pay a ~90ms import of a subtree it never touches."""

    from agent_runtime.core_cache.home import capture_for_harness_command

    capture_for_harness_command(SimpleNamespace(command="chat"))

    assert _seams.fingerprint_home_capture() == _seams.FingerprintHomeCapture(
        home=None, authoritative=False, eager=False, boot_site=None
    )


# --------------------------------------------------------------------------- #
# 3. Capture-once still wins
# --------------------------------------------------------------------------- #
def test_an_eager_capture_does_not_overwrite_one_already_taken(caplog):
    """If something beat the boot instant to it, that home is what fingerprints
    have already been taken under. Replacing it here would silently move the
    closure out from under them — a worse fault than the one being fixed — so the
    eager call stands down and the lazy receipt is the record."""

    core_cache.declare_fingerprint_home_boot_site("probe:late")
    with caplog.at_level(logging.WARNING, logger="agent_runtime.core_cache"):
        first = core_cache.resolved_fingerprint_home()
        second = core_cache.capture_fingerprint_home()

    assert second == first
    assert _seams.fingerprint_home_capture().eager is False, (
        "a capture taken lazily was relabelled as eager by the late call, which "
        "erases the only evidence that the instant was missed"
    )
    assert len(_warnings(caplog)) == 1, _warnings(caplog)
