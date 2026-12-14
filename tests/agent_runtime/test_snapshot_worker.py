"""The build accounting: the turn-overlap watch, and the ``--since`` window the observe verbs read."""

from __future__ import annotations

import json
import time
from argparse import Namespace

import pytest

from agent_runtime.chat_turn import turn_activity
from agent_runtime.observability import parse_duration


# ── the real worker ───────────────────────────────────────────────────────────


# ── fallback through the coalescer (fake peers) ──────────────────────────────


# ── the receipts ──────────────────────────────────────────────────────────────


def test_turn_watch_caps_ids_and_counts_the_rest():
    entries = [turn_activity.admitted_turn(turn_id=f"t{i}") for i in range(turn_activity.TURN_IDS_SHOWN + 2)]
    for entry in entries:
        entry.__enter__()
    try:
        with turn_activity.turn_overlap_watch() as watch:
            pass
    finally:
        for entry in reversed(entries):
            entry.__exit__(None, None, None)
    assert watch.receipt_value().endswith(",+2")
    with turn_activity.turn_overlap_watch() as quiet:
        pass
    assert quiet.receipt_value() == "-"


def test_parse_duration():
    assert parse_duration("90s").total_seconds() == 90
    assert parse_duration("2h").total_seconds() == 7200
    with pytest.raises(ValueError):
        parse_duration("2 hours")


