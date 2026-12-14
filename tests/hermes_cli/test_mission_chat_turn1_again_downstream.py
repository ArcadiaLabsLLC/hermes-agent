"""A chat's first turn records its first byte and waits on no concurrent build (lane h-turn1-again).

Live 2026-10-06 12:04 (local), Neko's new chat, turn ``b00deebf``: the turn ran on the argv
fallback lane without ``--stream`` (the launcher had recycled its connection), so the run handed
the runner no stream callback, the emitter never saw a reply-text delta, and the record carried no
``provider_first_byte`` though the codex stream logged its first substantive progress. Turns 2-4
(``--stream``) recorded it to the millisecond.

The same turn paid 522 ms of ``observability_catalog_walk_ms`` inside its write-ahead span: the
installed-skill catalog memo walked inline on every read past its 15 s TTL, while a snapshot
build was open across the turn (``builds_overlapped=1``). The memo now answers stale and refreshes
off the reader's thread.

Driven through the REAL handler (``_cmd_mission_chat_message``).
"""

from __future__ import annotations


import pytest

from agent_runtime.chat_turn import TURN_PHASES_KEY

from tests.hermes_cli.test_mission_chat_turn_phases import (  # type: ignore
    _drive,
    _record_on_disk,
    _streaming_provider,
    isolate_agent_runtime_root,  # (re-exported fixture)
    scripted_marks,  # (re-exported fixture)
)


@pytest.mark.parametrize("stream", [False, True], ids=["argv_no_stream", "streamed"])
def test_a_new_chats_first_turn_records_its_first_byte_on_either_lane(
    monkeypatch, capsys, isolate_agent_runtime_root, scripted_marks, stream
):
    """*Killing mutation:* wire ``stream_callback=None`` for a non-``--stream`` turn again --
    the ``argv_no_stream`` case records no ``provider_first_byte``."""

    turn_id = f"turn1_first_byte_{'stream' if stream else 'argv'}"
    _drive(monkeypatch, capsys, _streaming_provider(profile_timing={"resident_actor_reused": 1}),
           turn_id=turn_id, stream=stream)
    record = _record_on_disk(isolate_agent_runtime_root, turn_id)
    phases = record[TURN_PHASES_KEY]

    assert "provider_first_byte" in phases
    assert phases["request_assembled"] <= phases["provider_first_byte"] <= phases["stream_done"]
    # The non-streamed turn gets the stamp and nothing else: no segment element is invented.
    if not stream:
        assert not record.get("elements")


