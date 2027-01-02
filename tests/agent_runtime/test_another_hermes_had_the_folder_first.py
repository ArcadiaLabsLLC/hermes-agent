"""A terminal's ``hermes`` ran the chats of this computer before Eternia was opened: what an agent's message meets then, and
at the moment that Hermes ends."""

from __future__ import annotations

import pytest

from tests.agent_runtime.two_computers import _TELL, _Pair
from tests.waiting import wait_until

_A_TERMINALS_HERMES = """
from hermes_cli.gateway_runtime import ensure_gateway_runtime
from hermes_constants import get_hermes_home
assert ensure_gateway_runtime(get_hermes_home(), idle_exit=True).state == "ready"
"""
_WHO_RUNS_THEM = """
from gateway.runtime_ownership import live_runtime_owner
from hermes_constants import get_hermes_home
print("owner", live_runtime_owner(get_hermes_home()))
"""
#: Told to end, as ``hermes gateway stop`` and a closed terminal do; nobody waits for it here.
_IT_ENDS = """
import os, signal
from gateway.runtime_ownership import live_runtime_owner
from hermes_constants import get_hermes_home
os.kill(live_runtime_owner(get_hermes_home()), signal.SIGTERM)
"""


class _TakenFirst(_Pair):
    def before_the_service(self):
        # As a person's own: Eternia did not start it.
        code, output = self.agents["mika"].python(_A_TERMINALS_HERMES)
        assert code == 0, output


@pytest.fixture
def mikas_is_taken(tmp_path_factory):
    pair = _TakenFirst(tmp_path_factory.mktemp("pair"))
    yield pair
    print(pair.owner_logs())
    pair.end()


@pytest.mark.timeout(300)
@pytest.mark.live_system_guard_bypass  # real serves, whose homes and roots are this test's own folder
def test_a_message_sent_as_the_other_hermes_ends_is_answered_once(mikas_is_taken):
    """The first message is answered by the terminal's Hermes; the second is sent the moment that one is told to end."""
    (neko, mika), script, there = mikas_is_taken.computers, mikas_is_taken.new_script(), mikas_is_taken.there

    def owner():
        code, output = mika.python(_WHO_RUNS_THEM)
        assert code == 0, output
        return int(output.split("owner ")[-1].split()[0].replace("None", "0"))

    for ask, question, answer in (("ask one", "How many?", "Forty-two."), ("ask two", "How much?", "Ten pounds.")):
        script.on(ask, tool="agent_chat_send", args={"target": there, "message": question})
        script.on(question, text=answer)
        script.on(answer, text="thanks")
    eternias = mika.ready["pid"]  # its own: on Windows ``Popen`` knows only the venv's starter
    first = owner()
    assert first not in (0, eternias)
    code, output = neko.python(_TELL, "neko", "ask one")
    assert code == 0, output
    wait_until(lambda: script.heard("Forty-two."), 90, what="the answer of the terminal's Hermes")
    assert owner() == first

    code, output = mika.python(_IT_ENDS)
    assert code == 0, output
    code, output = neko.python(_TELL, "neko", "ask two")
    assert code == 0, output
    wait_until(lambda: script.heard("Ten pounds."), 90, what="the answer after the change")
    answers = script.heard("Forty-two.") + script.heard("Ten pounds.")  # each quotes its question
    asked = [body for words in ("How many?", "How much?") for body in script.heard(words) if body not in answers]
    assert (len(asked), len(answers)) == (2, 2)
    assert owner() == eternias
