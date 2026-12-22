"""A connection that attaches while another lets go of the same gateway session keeps the session."""

import pytest


pytestmark = pytest.mark.timeout(180)


def test_new_attachment_between_detach_and_reap_survives(monkeypatch):
    from tui_gateway import server

    first, second = object(), object()
    sid = "reconnect-during-release"
    record = dict(transport=first, close_on_disconnect=True)
    monkeypatch.setitem(server._sessions, sid, record)
    detach = server._detach_transport_from_sessions

    def reconnect_after_detach(transport, *, session_id=None):
        clientless = detach(transport, session_id=session_id)
        assert clientless == [(sid, record)]
        with server._session_resume_lock:
            server._rebind_live_transport(sid, record, second)
        return clientless

    monkeypatch.setattr(server, "_detach_transport_from_sessions", reconnect_after_detach)
    assert server._close_sessions_for_transport(first, session_id=sid) == (0, 0)
    assert server._sessions[sid] is record and server._session_transport_contains(record, second)
