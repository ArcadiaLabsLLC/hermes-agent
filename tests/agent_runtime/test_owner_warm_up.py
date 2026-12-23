"""A chat owner is ready before its first turn's machinery is warm, and no turn pays for that with a tool."""

from __future__ import annotations

import asyncio
import threading
import types

import pytest
from gateway import run as gateway_run

from agent_runtime.turn_run import warm_up_once_ready
from agent_runtime.turn_run import authority_policy
from agent_runtime.turn_run.owner_warm_up import wait_for_the_warm_up
from tests._downstream.load_wait import wait_for
from tests.agent_runtime.session_owner import persona_turns  # noqa: F401  (fixture)
from tools.registry import registry

pytestmark = pytest.mark.timeout(60)
_LATE_TOOL = "read_file"


@pytest.fixture
def slow_warm_up(monkeypatch):
    """The owner's warm-up brings a tool only at its end, which the test gives, and then fails."""
    begun, end = threading.Event(), threading.Event()

    def warm() -> int:
        import tools.schemas  # noqa: F401  (registers every tool)

        late = registry._tools.pop(_LATE_TOOL)
        registry._generation += 1
        begun.set()
        end.wait(30)
        registry._tools[_LATE_TOOL] = late
        registry._generation += 1
        raise RuntimeError("the rest of it failed")

    monkeypatch.setattr(gateway_run, "_warm_turn_machinery_sync", warm)
    yield begun, end
    end.set()


def test_a_first_message_sent_at_once_has_every_tool(slow_warm_up, persona_turns, monkeypatch):  # noqa: F811
    """The owner is ready while it still warms up; the first message waits for the end of that, though it fails."""
    (begun, end), (authority, model, _persona) = slow_warm_up, persona_turns
    assert begun.wait(10) and not end.is_set()
    turns, waits, asked = [], threading.Event(), authority_policy._stopped_before_its_agent
    monkeypatch.setattr(authority_policy, "_stopped_before_its_agent", lambda turn: waits.set() or asked(turn))
    first = threading.Thread(target=lambda: turns.append(authority.turn("hello")), daemon=True)
    first.start()
    wait_for(lambda: waits.is_set() or model.requests, 20)
    end.set()
    wait_for(lambda: turns, 20)
    authority.turn("and again")
    assert _LATE_TOOL in model.tools(-1) and model.tools(0) == model.tools(-1)
    assert turns[0].outcome == "completed"


class _Startup:
    """What of upstream's start-up this wraps: a warm-up that ends when the test says so, or none."""

    warms = True

    def __init__(self, sessions_only):
        self._sessions_only, self.warmed = sessions_only, 0

    def _start_startup_warmup(self):
        self.warmed += 1
        self.end = asyncio.Event()
        self._startup_warmup_task = asyncio.ensure_future(self.end.wait()) if self.warms else None


def test_a_full_gateway_warms_up_before_it_is_ready():
    """Only an owner of chats puts it off; there it begins once, at a turn that comes before ready too, and a Stop or a
    person's own setting ends the wait."""
    runtime = types.SimpleNamespace(publish_gateway_runtime_ready=lambda runner: None)
    warm_up_once_ready(_Startup, runtime)

    async def start():
        full, owner, off = _Startup(False), _Startup(True), _Startup(True)
        off.warms = False
        for runner in (full, owner, off):
            runner._start_startup_warmup()
        assert (full.warmed, owner.warmed) == (1, 0)
        wait_for_the_warm_up(full, lambda: False)  # upstream's own gate waited

        await asyncio.to_thread(wait_for_the_warm_up, owner, lambda: owner.warmed)  # its turn was stopped
        runtime.publish_gateway_runtime_ready(owner)
        await asyncio.sleep(0)
        assert owner.warmed == 1
        turn = asyncio.ensure_future(asyncio.to_thread(wait_for_the_warm_up, owner, lambda: False))
        assert not (await asyncio.wait({turn}, timeout=0.2))[0]
        owner.end.set()
        await asyncio.wait_for(turn, 5)
        await asyncio.wait_for(asyncio.to_thread(wait_for_the_warm_up, off, lambda: False), 5)

    asyncio.run(start())
