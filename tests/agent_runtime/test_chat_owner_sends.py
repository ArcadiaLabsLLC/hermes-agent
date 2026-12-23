"""What Eternia may send the session owner, on this computer and from a paired one, is the file Eternia checks its own
calls against (``hermes_mirrors.json`` there, entry "chat owner sends"): a verb or a field that is not in it is refused.

After a change of either list: ``python -m tests.agent_runtime.test_chat_owner_sends`` writes the file.
MUTATION: take ``text`` off ``prompt.submit`` in either list -> red."""

from __future__ import annotations

import json
from pathlib import Path

FIXTURE = Path(__file__).parents[1] / "fixtures" / "chat_owner_sends_v1.json"


def _lists() -> str:
    from agent_runtime.chats.sessions.acting_account import _CHANGES, _SENDS, ACTS
    from agent_runtime.serve_process.gateway_verbs import DEVICE_VERBS, DROPPED, MUTATIONS

    return json.dumps({
        "this_computer": {ACTS: "client_scope", **{verb: " ".join(sorted(fields)) for verb, fields in _SENDS.items()}},
        "this_computer_changes": " ".join(sorted(_CHANGES)),
        # ``DROPPED`` is taken off a device's call, not refused.
        "paired_device": {verb: " ".join(sorted({*spec.params, *DROPPED})) for verb, spec in DEVICE_VERBS.items()},
        "paired_device_changes": " ".join(sorted(MUTATIONS))}, indent=1, sort_keys=True) + "\n"


def test_the_file_eternia_checks_its_calls_against_is_what_is_let_through():
    assert FIXTURE.read_text(encoding="utf-8") == _lists()


if __name__ == "__main__":
    FIXTURE.write_text(_lists(), encoding="utf-8", newline="\n")
