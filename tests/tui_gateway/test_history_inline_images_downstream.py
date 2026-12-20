"""The fork's version of the live-reattach test from test_history_inline_images.py: the fork's _reattach_refusal takes keyword arguments."""
import pytest

import tui_gateway.server as srv
import tui_gateway.methods_session
from tests.tui_gateway.test_history_inline_images import DATA_URI, IMAGE_TURN


@pytest.mark.parametrize("inline_images", [True, False])
def test_resume_live_reattach_carries_the_switch(tmp_path, monkeypatch, inline_images):
    """The live-session fast path projects through ``_live_session_payload`` too."""
    from persistence_assembly import open_persistence, profile_scope

    home = tmp_path / ".hermes"
    home.mkdir(parents=True)
    db = open_persistence(profile_scope(home=home))
    record = {
        # In-memory history (no DB rows for the key): the payload projects from session["history"].
        "history": list(IMAGE_TURN), "display_history_prefix": [], "last_active": 0.0, "running": False,
        "session_key": "live-img", "source": "desktop",
    }
    monkeypatch.setattr(srv, "_get_db", lambda: db)
    monkeypatch.setattr(srv, "_find_live_session_by_key", lambda key, *_a: ("live-sid", record))
    monkeypatch.setattr(srv, "_profile_home", lambda _p: None)
    monkeypatch.setattr(srv, "_reattach_refusal", lambda *_a, **_k: None)
    monkeypatch.setattr(srv, "_cancel_ws_orphan_reap", lambda *_a: None)
    monkeypatch.setattr(srv, "_child_run_active", lambda *_a: False)
    known = set(srv._sessions)
    srv._sessions["live-sid"] = record
    try:
        resp = srv._methods["session.resume"](
            1, {"session_id": "live-img", "inline_images": inline_images})
        assert "error" not in resp, resp
        text = resp["result"]["messages"][0]["text"]
        assert (DATA_URI in text) is inline_images
        assert ("[image]" in text) is not inline_images
    finally:
        srv._sessions.pop("live-sid", None)
        for sid in [s for s in srv._sessions if s not in known]:
            srv._sessions.pop(sid, None)
        db.close()
