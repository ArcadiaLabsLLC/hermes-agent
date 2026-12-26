"""Waiting for the pushes an account's lane sends (``serve.socket.asked_pushes``)."""

from __future__ import annotations

from agent_runtime.serve.socket import asked_pushes
from tests.waiting import wait_until


def all_told() -> None:
    """Every push published so far was sent, refused or is owed: a lane is there from the publish to its end."""

    wait_until(lambda: not asked_pushes._lanes, timeout=5, what="the lanes to end")
