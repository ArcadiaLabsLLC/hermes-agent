"""Behavioral controls for optional, persona-independent Console suggestions."""
from copy import deepcopy
from threading import Event
from types import SimpleNamespace
import time

import pytest
from tests.serve_authority import minted

from agent_runtime.console import SuggestionRefused, SuggestionSettings, suggestion_home
from agent_runtime.console import SuggestionStore
from agent_runtime.console import service as lifecycle


def test_policy_default_off_atomic_cas_and_independent_disable(tmp_path):
    settings = SuggestionSettings(tmp_path)
    first = settings.read()
    assert first["enabled"] is False
    assert not (tmp_path / "state").exists()
    current = settings.write({"expected_revision": first["settings_revision"], "mode": "auto",
        "cooldown_seconds": 100000})
    assert current["enabled"] is True
    with pytest.raises(SuggestionRefused, match="stale_revision"):
        settings.write({"expected_revision": first["settings_revision"], "mode": "off"})
    disabled = settings.write({"expected_revision": current["settings_revision"], "mode": "off"})
    assert disabled["enabled"] is False
    assert disabled["cooldown_seconds"] == current["cooldown_seconds"]


def test_invalid_saved_tuning_still_allows_independent_disable(tmp_path):
    (tmp_path / "config.yaml").write_text("plugins:\n  entries:\n    eternia-harness:\n      settings:\n        console_suggestions_mode: auto\n        console_suggestions_cooldown_seconds: bad\n", encoding="utf-8")
    settings = SuggestionSettings(tmp_path)
    current = settings.read()
    assert current["enabled"] is False and current["cooldown_seconds"] == 3
    assert current["reason"] == "config_invalid" and current["writable"]
    assert settings.write({"expected_revision": current["settings_revision"], "mode": "off"})["enabled"] is False


def test_malformed_config_fail_closed_without_overwrite(tmp_path):
    path = tmp_path / "config.yaml"
    original = "plugins: [broken"
    path.write_text(original, encoding="utf-8")
    settings = SuggestionSettings(tmp_path)
    assert settings.read()["enabled"] is False
    with pytest.raises(Exception):
        settings.write({"expected_revision": "invalid", "mode": "auto"})
    assert path.read_text(encoding="utf-8") == original


def test_receipts_prevent_repeat_calls_after_payload_eviction():
    store = SuggestionStore(payload_limit=1)
    for number in range(3):
        assert store.claim(str(number), {"session_id": str(number)}, time.time()) == "claimed"
        store.finish(str(number), text="What next?")
    assert store.read("0")["state"] == "none"
    assert store.claim("0", {"session_id": "0"}, time.time()) == "existing"
    assert store.read("2")["text"] == "What next?"


def test_capacity_retains_live_receipts_and_provider_slots():
    store = SuggestionStore(receipt_limit=2)
    assert store.claim("a", {"session_id": "a"}, time.time()) == "claimed"
    assert store.claim("b", {"session_id": "a"}, time.time()) == "capacity_limited"
    assert store.claim("b", {"session_id": "b"}, time.time()) == "claimed"
    assert store.claim("c", {"session_id": "c"}, time.time()) == "capacity_limited"
    store.finish("a", text="Next?")
    assert store.claim("c", {"session_id": "c"}, time.time()) == "capacity_limited"
    assert store.claim("a", {"session_id": "a"}, time.time()) == "existing"


@pytest.fixture
def service(tmp_path, monkeypatch):
    source = {"source_turn_id": "turn", "source_revision": "revision", "source_time": time.time()}
    svc = lifecycle.ConsoleSuggestions(tmp_path, install_id=lambda: "install", validate=lambda subject: None, context_reader=lambda *a: deepcopy(source),
        generator=lambda session, turn: {"text": "[foo] を説明して", "provider": "p", "model": "m"})
    yield svc, source
    svc.close()


def subject(session="chat"):
    return dict(zip(lifecycle.IDENTITY_KEYS, ("install", "workspace", "persona", "instance", session, "account")))


def caller(connection="connection"):
    return SimpleNamespace(connection_key=connection, caller=None, authority=minted(lifecycle.CHAT_PREFIX + ".subscribe"), emit=lambda frame: None, push=lambda *a: None)


def enable(svc):
    return svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "auto", "cooldown_seconds": 0})


def observed(svc, who):
    sub = lifecycle.Subscription("sub", caller(), who)
    svc.subscriptions[sub.id] = sub


def test_off_never_reads_context_or_creates_cache_or_worker(service):
    svc, _ = service
    svc.context_reader = lambda *a: pytest.fail("off read history")
    assert svc.subscribe(caller(), subject())["state"] == "disabled"
    assert svc.read(subject())["state"] == "disabled"
    assert svc.pool is None
    assert not (svc.home / "state" / "console_suggestions.sqlite3").exists()
    assert svc.subscribe(caller())["enabled"] is False
    assert svc.pool is None


def test_disable_during_context_read_does_not_dispatch(service):
    svc, source = service
    enable(svc)
    observed(svc, subject())
    def read(*args):
        svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "off"})
        return deepcopy(source)
    svc.context_reader = read
    svc.generator = lambda *a: pytest.fail("disabled before dispatch")
    svc._work(subject())
    assert svc.settings_read()["enabled"] is False


def test_shared_observer_recovers_and_off_releases_it(service):
    svc, _ = service
    attaches, releases = [], []
    def observe(frame, dropped):
        attaches.append(dropped)
        return lambda: releases.append(True)
    svc.observe = observe
    svc.context_reader = lambda *a: {"reason": "turn_active"}
    enable(svc)
    svc.subscribe(caller(), subject())
    assert len(attaches) == 1
    attaches[0]()
    assert len(releases) == 1
    svc.settings_read()
    assert len(attaches) == 2
    svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "off"})
    assert len(releases) == 2
    assert not (svc.home / "state" / "console_suggestions.sqlite3").exists()
    assert svc.subscribe(caller())["enabled"] is False


def test_completed_source_generates_once_and_read_rechecks_revision(service):
    svc, source = service
    enable(svc)
    observed(svc, subject())
    calls = []
    svc.generator = lambda session, turn: calls.append((session, turn)) or {"text": "好", "provider": "p", "model": "m"}
    svc._work(subject())
    ready = svc.read(subject())
    assert ready["state"] == "ready" and ready["text"] == "好"
    svc._work(subject())
    assert len(calls) == 1
    source["source_revision"] = "rewound"
    assert svc.read(subject())["state"] == "none"


@pytest.mark.parametrize("status,reason", [(401, "auth"), (403, "auth"), (429, "rate_limit"), (500, "provider")])
def test_failures_are_sanitized_dismissible_and_not_retried(service, status, reason):
    svc, _ = service
    enable(svc)
    observed(svc, subject())
    calls = []
    def fail(session, turn):
        calls.append(True)
        error = RuntimeError("private credential must never escape")
        error.status_code = status
        raise error
    svc.generator = fail
    svc._work(subject())
    entry = svc.read(subject())
    assert entry["state"] == "unavailable" and entry["reason"] == reason
    assert "private credential" not in str(entry) and "text" not in entry
    svc._work(subject())
    assert len(calls) == 1
    svc.dismiss(subject(), {"entry_id": entry["entry_id"], "expected_revision": entry["entry_revision"]})
    assert svc.read(subject())["state"] == "none"


def test_a_dismissed_draft_stays_dismissed_for_the_live_session(service):
    """A dismissed draft is not regenerated or shown again while this serve process lives. Killing mutation:
    ``dismiss`` forgetting the attempt (or the store dropping its receipt) -> the next work claims afresh, calls
    the generator and the draft is ``ready`` again, red."""
    svc, _ = service
    enable(svc)
    observed(svc, subject())
    calls = []
    svc.generator = lambda session, turn: calls.append(1) or {"text": "Next?", "provider": "p", "model": "m"}
    svc._work(subject())
    entry = svc.read(subject())
    svc.dismiss(subject(), {"entry_id": entry["entry_id"], "expected_revision": entry["entry_revision"]})
    svc._work(subject())
    again = svc.read(subject())
    assert len(calls) == 1 and again["state"] == "none" and again["reason"] == "dismissed" and "text" not in again


def test_actual_route_is_reported(service):
    svc, _ = service
    enable(svc)
    observed(svc, subject())
    svc.generator = lambda session, turn: {"text": "好", "provider": "custom", "model": "actual"}
    svc._work(subject())
    assert svc.read(subject())["usage"] == {"provider": "custom", "model": "actual"}


def test_disable_during_call_discards_result_and_keeps_attempt_receipt(service):
    svc, _ = service
    enable(svc)
    observed(svc, subject())
    def generate(session, turn):
        svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "off"})
        return {"text": "Should never appear", "provider": "p", "model": "m"}
    svc.generator = generate
    svc._work(subject())
    assert svc.read(subject())["state"] == "disabled"
    assert not svc.subscriptions
    (row,) = svc.store._attempts.values()
    assert (row["state"], row["text"]) == ("none", None)


def test_dismiss_revision_does_not_write_transcript(service):
    svc, _ = service
    enable(svc)
    observed(svc, subject())
    svc._work(subject())
    entry = svc.read(subject())
    with pytest.raises(SuggestionRefused, match="stale_revision"):
        svc.dismiss(subject(), {"entry_id": entry["entry_id"], "expected_revision": 99})
    result = svc.dismiss(subject(), {"entry_id": entry["entry_id"], "expected_revision": entry["entry_revision"]})
    assert result["state"] == "none" and "text" not in result
    assert not (svc.home / "state.db").exists()


def test_manual_mode_persists_as_the_one_stored_fact(tmp_path):
    settings = SuggestionSettings(tmp_path)
    current = settings.write({"expected_revision": settings.read()["settings_revision"], "mode": "manual"})
    assert current["mode"] == "manual" and current["enabled"] is True
    assert SuggestionSettings(tmp_path).read()["mode"] == "manual"
    from hermes_cli.config import read_user_config_raw
    with suggestion_home(tmp_path):
        raw = read_user_config_raw()
    saved = raw["plugins"]["entries"]["eternia-harness"]["settings"]
    assert saved["console_suggestions_mode"] == "manual" and "console_suggestions_enabled" not in saved
    with pytest.raises(SuggestionRefused, match="changes_required"):
        settings.write({"expected_revision": current["settings_revision"], "enabled": True})
    with pytest.raises(SuggestionRefused, match="invalid_mode"):
        settings.write({"expected_revision": current["settings_revision"], "mode": "other"})


def test_manual_observation_and_turn_events_never_read_history_or_dispatch(service):
    svc, _ = service
    svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "manual"})
    svc.context_reader = lambda *args: pytest.fail("Manual read history without a click")
    svc.generator = lambda *args: pytest.fail("Manual generated without a click")
    assert svc.subscribe(caller(), subject())["state"] == "idle"
    svc.changed()
    svc.turn_changed(["--session-id", "chat"], started=True)
    svc.turn_changed(["--session-id", "chat"], started=False)
    svc.settings_read()
    svc._work(subject())  # An automatic worker cannot spend a Manual call either.
    assert svc.pool is None and not svc.pending and not (svc.home / "state" / "console_suggestions.sqlite3").exists()


def test_manual_request_is_connection_scoped_deduplicated_and_off_discards_inflight(service):
    from tests.waiting import wait_until
    svc, _ = service
    policy = svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "manual", "cooldown_seconds": 0})
    svc.subscribe(caller(), subject())
    entered, release = Event(), Event()
    calls = []
    def generate(session, turn):
        calls.append((session, turn))
        entered.set()
        assert release.wait(5)
        return {"text": "Next step?", "provider": "p", "model": "m"}
    svc.generator = generate
    params = {"expected_policy_epoch": policy["policy_epoch"]}
    with pytest.raises(SuggestionRefused, match="conversation_not_observed"):
        svc.request(caller("foreign"), subject(), params)
    with pytest.raises(SuggestionRefused, match="stale_revision"):
        svc.request(caller(), subject(), {"expected_policy_epoch": "old"})
    assert svc.request(caller(), subject(), params)["accepted"]
    assert entered.wait(5)
    assert svc.read(subject())["state"] == "generating"
    assert svc.request(caller(), subject(), params)["accepted"]
    assert not svc.pending and len(calls) == 1
    svc.settings_write({"expected_revision": policy["settings_revision"], "mode": "off"})
    release.set()
    wait_until(lambda: not svc.running, timeout=5)
    assert svc.read(subject())["state"] == "disabled"
    (row,) = svc.store._attempts.values()
    assert (row["state"], row["text"]) == ("none", None)
    with pytest.raises(SuggestionRefused):
        svc.request(caller(), subject(), params)


def test_manual_one_click_generates_and_repeated_request_reuses_the_receipt(service):
    from tests.waiting import wait_until
    svc, _ = service
    policy = svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "manual", "cooldown_seconds": 0})
    svc.subscribe(caller(), subject())
    calls = []
    svc.generator = lambda session, turn: calls.append((session, turn)) or {"text": "Next step?", "provider": "p", "model": "m"}
    params = {"expected_policy_epoch": policy["policy_epoch"]}
    assert svc.request(caller(), subject(), params)["accepted"]
    wait_until(lambda: not svc.running and not svc.pending, timeout=5)
    assert svc.read(subject())["text"] == "Next step?"
    assert svc.request(caller(), subject(), params)["accepted"]
    wait_until(lambda: not svc.running and not svc.pending, timeout=5)
    assert len(calls) == 1 and svc.read(subject())["text"] == "Next step?"


@pytest.mark.parametrize("fails", [False, True], ids=["provider-success", "provider-failure"])
def test_disable_during_call_skips_the_post_call_context_read(service, fails):
    """RT-SUGGESTION-POST-CALL-CONTEXT-FENCE: once the policy is off after the provider call, the result is
    discarded WITHOUT re-reading native history; the receipt is still finished. Killing mutation:
    ``_source_current`` reading the context before its policy check — two reads, not one."""
    svc, source = service
    enable(svc)
    observed(svc, subject())
    reads = []
    svc.context_reader = lambda *a: reads.append(a) or deepcopy(source)

    def generate(session, turn):
        svc.settings_write({"expected_revision": svc.settings_read()["settings_revision"], "mode": "off"})
        if fails:
            raise RuntimeError("provider down")
        return {"text": "Should never appear", "provider": "p", "model": "m"}

    svc.generator = generate
    svc._work(subject())
    assert len(reads) == 1, "a disabled publication paid a post-call history read"
    (row,) = svc.store._attempts.values()
    assert row["state"] in ("none", "unavailable")
