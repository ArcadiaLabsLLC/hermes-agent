"""Real profile stores, the operator runner, native gateway sessions and a loopback HTTP model."""

from collections import Counter
from contextlib import ExitStack, closing
from threading import Event

import pytest

from agent_runtime.chat_turn import operator_gateway_session
from agent_runtime.upstream_doors import session_store
from agent_runtime.chat_session_scope import ChatHeadSource, ChatSessionScope
from agent_runtime.chat_session_writer import ChatSessionWriterLease
from agent_runtime.conversations.in_process_peer import InProcessPeer
from agent_runtime.chat_turn import AgentRunRequest, ProfileAgentRunner, ProfileRunnerError
from hermes_cli.profiles import get_profile_dir
from hermes_constants import get_hermes_home
from persistence.conversation.messages import TranscriptRead
from tests.agent_runtime.held_model_turn import HeldModel, Running


@pytest.fixture
def profiles(monkeypatch):
    monkeypatch.setenv("HERMES_HEAD_HOME", str(get_hermes_home()))
    with ExitStack() as cleanup:
        model = HeldModel()
        model.hold = False

        def configure(home):
            model.configure(home)
            # Isolate operator model traffic from the optional background call for a chat title.
            with (home / "config.yaml").open("a", encoding="utf-8") as config:
                config.write("auxiliary:\n  title_generation:\n    enabled: false\n")

        configure(get_hermes_home())
        cleanup.callback(model.close)
        runners, homes, stores = {}, {}, {}
        for name in ("peer-a", "peer-b"):
            home = get_profile_dir(name).resolve()
            home.mkdir(parents=True)
            configure(home)
            homes[name] = home
            scope = ChatSessionScope(home, ChatHeadSource.ENV_HEAD_HOME)
            lease = cleanup.enter_context(closing(ChatSessionWriterLease(scope)))
            stores[name] = session_store(lease.db)
            runners[name] = ProfileAgentRunner(session_db=lease.db)

        def send(name, chat, message=None):
            return Running(lambda: runners[name].run(AgentRunRequest(
                profile=name, session_id=chat, root_chat_session_id=chat,
                model="test-model", enabled_toolsets=[],
                user_message=message or "probe " + chat,
            )))

        # Include every real peer constructed by the lane, even the double-start on the old code.
        peers = []
        init = InProcessPeer.__init__

        def track(peer, *args, **kwargs):
            init(peer, *args, **kwargs)
            peers.append(peer)
            cleanup.callback(peer.close)

        monkeypatch.setattr(InProcessPeer, "__init__", track)
        yield send, homes, stores, model, peers


def test_losing_one_profile_leaves_the_other_profiles_waiting_send_intact(profiles, monkeypatch):
    send, homes, stores, model, peers = profiles
    from agent_runtime.conversations.in_process_peer import _install_gateway_methods

    # Install through the embedded entry point before instrumenting the native turn thread.
    _install_gateway_methods()
    from tui_gateway import server

    waiting = {chat: Event() for chat in ("a-close", "b-remains")}
    resume = Event()
    invoke = server._invoke_agent

    def pause_before_door(sid, session, state, *args, **kwargs):
        # These are accepted native submits, poised to enter each agent's operator turn door.
        waiting[state.agent.session_id].set()
        assert resume.wait(40)
        return invoke(sid, session, state, *args, **kwargs)

    monkeypatch.setattr(server, "_invoke_agent", pause_before_door)
    a, b = send("peer-a", "a-close"), send("peer-b", "b-remains")
    try:
        assert all(event.wait(35) for event in waiting.values()), (a.error, b.error)
        actor_b = operator_gateway_session._actors[homes["peer-b"], "b-remains"]
        session_b = server._sessions[actor_b.sid]
        next(peer for peer in peers if peer.home == homes["peer-a"]).close()
        with pytest.raises(ProfileRunnerError, match="engine stopped"):
            a.join(10)
        assert server._sessions[actor_b.sid] is session_b
    finally:
        resume.set()
    result = b.join()
    assert result.session_id == "b-remains" and result.final_response == "Thanks, noted."
    assert sum("probe b-remains" in str(body["messages"][-1]) for body in model.requests) == 1
    messages = stores["peer-b"].messages.read_transcript("b-remains", TranscriptRead())
    assert [m.role for m in messages if m.role in {"user", "assistant"}] == ["user", "assistant"]
    assert not stores["peer-a"].messages.read_transcript("b-remains", TranscriptRead())
    assert not operator_gateway_session.has_open_session("a-close")


def test_simultaneous_first_sends_share_one_worker_and_each_reach_their_chat(profiles, monkeypatch):
    send, homes, stores, model, peers = profiles
    acquired, contending, release = Event(), Event(), Event()
    acquire = operator_gateway_session._gateway_peer
    write = InProcessPeer.write

    def meet(home):
        if home == homes["peer-a"] and acquired.is_set():
            contending.set()
        return acquire(home)

    def hold_handshake(peer, frame):
        if peer.home == homes["peer-a"] and frame.get("method") == "client.capabilities":
            acquired.set()
            assert release.wait(45)
        return write(peer, frame)

    monkeypatch.setattr(operator_gateway_session, "_gateway_peer", meet)
    monkeypatch.setattr(InProcessPeer, "write", hold_handshake)
    one = send("peer-a", "a-first")
    try:
        assert acquired.wait(30), one.error
        two = send("peer-a", "a-second")
        assert contending.wait(30), two.error
        # Another store can complete a real send while the first store's handshake is suspended.
        assert send("peer-b", "independent").join(35).session_id == "independent"
    finally:
        release.set()
    assert [one.join().session_id, two.join().session_id] == ["a-first", "a-second"]
    assert len([peer for peer in peers if peer.home == homes["peer-a"]]) == 1
    calls = Counter(str(request["messages"][-1]["content"]) for request in model.requests)
    for chat in ("a-first", "a-second"):
        assert sum(count for text, count in calls.items() if "probe " + chat in text) == 1
        assert sum(m.role == "assistant" for m in stores["peer-a"].messages.read_transcript(chat, TranscriptRead())) == 1


def test_delayed_disconnect_after_reopen_preserves_the_replacement_and_its_send(profiles, monkeypatch):
    send, homes, stores, model, peers = profiles
    chat = "reopened-chat"
    assert send("peer-a", chat, "original message").join().session_id == chat
    assert send("peer-a", "old-attachment").join().session_id == "old-attachment"
    old_actor = operator_gateway_session._actors[homes["peer-a"], "old-attachment"]
    old = peers[0]
    detached, report_loss = Event(), Event()
    lost = old.lost

    def delayed_loss():
        # InProcessPeer.close has already released the actual native transport and its sessions.
        detached.set()
        assert report_loss.wait(35)
        lost()

    monkeypatch.setattr(old, "lost", delayed_loss)
    closing = Running(old.close)
    waiting, resume = Event(), Event()
    write = InProcessPeer.write

    def hold_replacement(peer, frame):
        if peer is not old and frame.get("method") == "prompt.submit":
            waiting.set()
            assert resume.wait(35)
        return write(peer, frame)

    monkeypatch.setattr(InProcessPeer, "write", hold_replacement)
    try:
        assert detached.wait(30)
        replacement = send("peer-a", chat, "replacement message")
        assert waiting.wait(30), replacement.error
        replacement_peer = peers[-1]
        releases = []
        release_session = replacement_peer.release_session

        def record_release(sid=None):
            releases.append(sid)
            release_session(sid)

        monkeypatch.setattr(replacement_peer, "release_session", record_release)
        old_actor.close()
        assert not releases, "an old actor tried to detach through its replacement's transport"
        report_loss.set()
        closing.join()
    finally:
        report_loss.set()
        resume.set()
    assert replacement.join().final_response == "Thanks, noted."
    assert operator_gateway_session.has_open_session(chat)
    assert send("peer-a", "another-chat").join().session_id == "another-chat"
    assert len(peers) == 2
    messages = stores["peer-a"].messages.read_transcript(chat, TranscriptRead())
    assert [m.content for m in messages if m.role == "user"] == ["original message", "replacement message"]
    assert sum(m.role == "assistant" for m in messages) == 2


def test_a_failed_handshake_releases_its_reservation_for_the_next_send(profiles, monkeypatch):
    from agent_runtime.conversations.model import ConversationError, Refusal

    send, _homes, _stores, model, peers = profiles
    write = InProcessPeer.write

    def refuse(peer, frame):
        if frame.get("method") == "client.capabilities":
            raise ConversationError(Refusal.WORKER_LOST)
        return write(peer, frame)

    with monkeypatch.context() as failing:
        failing.setattr(InProcessPeer, "write", refuse)
        with pytest.raises(ProfileRunnerError):
            send("peer-a", "retry-open").join()
    assert all(not peer.alive for peer in peers)
    assert not model.requests
    assert send("peer-a", "retry-open").join().session_id == "retry-open"
    assert len(peers) == 2 and peers[-1].alive
