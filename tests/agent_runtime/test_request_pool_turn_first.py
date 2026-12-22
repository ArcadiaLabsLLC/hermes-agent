"""A chat turn's preparation runs before the reads it set off (lane w1123q-replytimings, 2026-11-23).

Read live on the owner's serve: three Home turns' own work was 453-625 ms of CPU
(``send_prep_receipt own_cpu_ms``) and their accept -> ``request_sent`` took 8.1, 9.3 and 11.2 s;
the CPU went to the reads the new chat set off on the shared and read lanes (``top_threads``
``harness-serve_0:5000``, ``harness-serve-read_2:3203``). A shared- or read-lane job that would
start while a turn is between its accept and its ``request_sent`` now waits for that request to
leave, bounded by ``TURN_PREP_HOLD_MAX_S``; a job the turn submits itself is never held.

Killing mutation (recorded in the CHANGE commit): ``_hold_for_turn_prep`` returning at once ->
``test_a_read_waits_for_a_preparing_turn_to_send`` reddens (the read runs inside the window).
"""

from __future__ import annotations

import logging
import time

import pytest

from agent_runtime.serve_process import request_pool
from agent_runtime.serve_process.request_pool import RequestPool


@pytest.fixture
def pool():
    pool = RequestPool(2)
    yield pool
    pool.shutdown()


def test_with_no_turn_preparing_nothing_waits(pool, caplog):
    with caplog.at_level(logging.INFO, logger=request_pool.__name__):
        started = time.monotonic()
        ran_at = pool.submit_read(time.monotonic, label="x").result(timeout=10)
    assert ran_at - started < 0.2
    assert not [r for r in caplog.records if r.getMessage().startswith("lane_held_for_turn")]
