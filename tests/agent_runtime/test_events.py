import json

import pytest

from hermes_time import now

from agent_runtime.vocabulary import EventPayloadTooLarge
from agent_runtime.store import EventLog
from agent_runtime.vocabulary import Event


def test_event_log_appends_jsonl_and_reads_it_back(isolate_agent_runtime_root):
    log = EventLog()
    first = Event(ts=now(), type="persona_instance.created", task_id="task_1", run_id=None, persona_id=None)
    second = Event(
        ts=now(),
        type="persona_instance.steered",
        task_id="task_1",
        run_id=None,
        persona_id="pm",
        payload={"from": "created", "to": "pm_triage"},
    )

    log.append(first)
    log.append(second)

    raw_lines = (isolate_agent_runtime_root / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(raw_lines) == 2
    assert json.loads(raw_lines[1])["payload"] == {"from": "created", "to": "pm_triage"}
    assert [event for _, event in log.iter_from_offset(0) if event.ts >= first.ts] == [first, second]


def test_event_log_rejects_payloads_over_4kb_and_does_not_write(isolate_agent_runtime_root):
    log = EventLog()
    event = Event(
        ts=now(),
        type="persona_instance.created",
        task_id="task_1",
        run_id=None,
        persona_id=None,
        payload={"blob": "x" * 5000},
    )

    with pytest.raises(EventPayloadTooLarge):
        log.append(event)

    assert not (isolate_agent_runtime_root / "events.jsonl").exists()
