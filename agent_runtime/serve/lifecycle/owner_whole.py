"""Whether a chat owner runs with the whole of Eternia's part, and where that part is put on the gateway.

Upstream loads the first profile's plugins on a thread of its own while the main thread still imports the gateway, and
starts without a plugin that failed. So what the eternia-harness plugin changes in the gateway goes on in one place,
once the gateway is whole, and an owner answers :data:`WHOLE` only when nothing of it is missing. An attach asks for
that word: one that cannot say it is asked to leave, and the next attach starts another (``owner_change``).

Beside it stands :data:`ENGINES`, which engine folders the process really imports from (``runtime.engines.in_use``). That
another process answers for them now is told once, by the new one, as soon as it is whole and can be asked.
The control socket answers programs of this computer's user alone, never a ticket, a paired device or a messaging user.
"""

from __future__ import annotations

import functools
import itertools
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agent_runtime.providers import tell_engine_changes, tell_engines_at_the_start
from agent_runtime.serve.lifecycle.loaded_report import say_what_is_loaded
from agent_runtime.vocabulary import when_whole

__layer__ = "lanes"
__all__ = ["ENGINES", "PROBLEMS", "RAN", "WHOLE", "missing_in", "missing_in_this_process", "put_on_the_owner"]

logger = logging.getLogger(__name__)

#: In the owner's ``identify`` answer: true, absent otherwise.
WHOLE = "eternia_whole"
#: In the same answer: ``{pack: folder}``.
ENGINES = "eternia_engines"
#: And ``{pack: why this process does not use it}``.
PROBLEMS = "eternia_engine_problems"
#: And ``{pack: folder}`` of those that finished real work in it.
RAN = "eternia_engines_ran"
#: And how the agents' bots on chat apps stand (``messaging.bots_here``); absent on a phone, which has none.
BOTS = "eternia_bots"
_FAILED = re.compile(rb"Failed to load plugin 'eternia-harness': ([^\r\n]+)")
_LOG_TAIL = 256 * 1024

#: What the gateway still lacks (None: nothing).
_lacks: list[str | None] = ["Eternia's part was not put on the gateway"]


def put_on_the_owner(changes: Callable[[], None]) -> None:
    """Run ``changes`` once ``gateway.run`` is whole; a process that never imports it needs none of them. Each must
    bear being put on again: every profile's registration calls this."""

    def put(_gateway: Any) -> None:
        try:
            changes()
            _tell_it_is_whole()
            say_what_is_loaded()
            tell_engine_changes(start_is_told=True)
            _lacks[0] = None
        except Exception as exc:  # said by the attach; raised here it would end whatever imports the gateway
            _lacks[0] = f"{type(exc).__name__}: {exc}"
            logger.exception("Eternia's part could not be put on the gateway")

    when_whole("gateway.run", "eternias-part", put)


def missing_in_this_process(home: Path) -> str | None:
    """What the owner in this process lacks of Eternia's part, ``home`` being its main profile; None when whole."""
    from agent_runtime.turn_run import harness_guard_loaded
    from hermes_constants import reset_hermes_home_override, set_hermes_home_override

    if _lacks[0] is not None:
        return _lacks[0]
    token = set_hermes_home_override(home)
    try:
        # What the profile really holds, never that its registration ran to the end: one that upstream gave up as too
        # slow runs on, and what it registers is thrown away.
        return None if harness_guard_loaded() else "the eternia-harness plugin did not load"
    finally:
        reset_hermes_home_override(token)


def _tell_it_is_whole() -> None:
    from gateway import control_socket

    from agent_runtime.install_roots import runs_here
    from agent_runtime.providers import engines_here

    identify = control_socket.build_identify_payload
    if hasattr(identify, "__wrapped__"):
        return
    whole_answers = itertools.count()

    @functools.wraps(identify)
    def with_the_word() -> dict[str, Any]:
        # MUTATION: answer HERMES_ENGINE_PACKS and test_an_owner_says_the_engine_folder_it_uses reads the other one.
        engines, problems, ran = engines_here()
        said = {**identify(), ENGINES: engines, PROBLEMS: problems, RAN: ran}
        if runs_here("agent_runtime.messaging.platforms"):
            from agent_runtime.messaging import bots_here

            said[BOTS] = bots_here()
        # MUTATION: say it always and test_an_owner_whose_plugin_failed_does_not_say_it_is_whole reddens.
        whole = missing_in_this_process(Path(said.get("hermes_home") or ".")) is None
        # Not at the first: that one the gateway asks of itself, before its socket is open. An attach asks several times.
        # MUTATION: tell it at each and test_a_new_chat_process_tells_once_that_it_can_be_asked hears it again.
        if whole and next(whole_answers) == 1:
            tell_engines_at_the_start()
        return {**said, WHOLE: True} if whole else said

    control_socket.build_identify_payload = with_the_word


def missing_in(root: Path) -> str:
    """What the log of ``root``'s owner says of the load that failed last."""
    try:
        with open(root / "logs" / "agent.log", "rb") as log:
            log.seek(max(0, log.seek(0, 2) - _LOG_TAIL))
            found = _FAILED.findall(log.read())
    except OSError:
        found = []
    return found[-1].decode("utf-8", "replace").strip()[:300] if found else "see its log"
