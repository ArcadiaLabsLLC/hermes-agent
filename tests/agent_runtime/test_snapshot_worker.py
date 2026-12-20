"""The ``--since`` window the observe verbs read."""

from __future__ import annotations

import json
import time
from argparse import Namespace

import pytest

from agent_runtime.observability import parse_duration


# ── the real worker ───────────────────────────────────────────────────────────


# ── fallback through the coalescer (fake peers) ──────────────────────────────


# ── the receipts ──────────────────────────────────────────────────────────────


def test_parse_duration():
    assert parse_duration("90s").total_seconds() == 90
    assert parse_duration("2h").total_seconds() == 7200
    with pytest.raises(ValueError):
        parse_duration("2 hours")


