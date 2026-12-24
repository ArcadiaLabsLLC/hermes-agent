"""A message's time stands once before it, also where the system calls its time zone by several words (Windows)."""

import pytest
from gateway import message_timestamps
from persistence.sqlite.conversation._store import rules

from agent_runtime.messaging import read_every_zone_name

SENT = 1_777_383_653.0


@pytest.fixture
def zone(monkeypatch):
    # Put back after the test: the same change is made by the plugin of a real process.
    for module in (message_timestamps, rules):
        monkeypatch.setattr(module, "_TIMESTAMP_PREFIX_RE", module._TIMESTAMP_PREFIX_RE)

    def named(name):
        monkeypatch.setattr(message_timestamps, "safe_strftime",
                            lambda when, form: when.strftime(form.replace("%Z", name)))
        read_every_zone_name()

    return named


@pytest.mark.parametrize("name", ["EST", "+03", "Eastern Standard Time", "W. Europe (Sommerzeit)", "Mitteleuropäische Zeit"])
def test_a_message_time_stands_once(zone, name):
    zone(name)
    shown = message_timestamps.render_user_content_with_timestamp("hi", SENT)
    assert shown.endswith(f" {name}] hi")
    # Shown again later: still its own time, and one stamp.
    assert message_timestamps.render_user_content_with_timestamp(shown, SENT + 86_400) == shown
    assert rules.strip_leading_message_timestamps(shown) == ("hi", SENT)


@pytest.mark.parametrize("text", ["[Tue 2026-04-28 13:40:53 see [1] hi", "[Tue 2026-04-28 13:40:53 a\nb] hi", "[Tue, at noon] hi"])
def test_what_a_person_wrote_in_brackets_stays(zone, text):
    zone("Eastern Standard Time")
    assert message_timestamps.strip_leading_message_timestamps(text) == (text, None)
    assert rules.strip_leading_message_timestamps(text) == (text, None)
