"""B11 at the public dispatcher, with real scoped chats, goal engine, Identity edits and work journal."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import threading

import pytest

from agent_runtime.agents import PersonaInstanceStore
from agent_runtime.chat_turn import chat_goal
from agent_runtime.chat_views import mission_list
from agent_runtime.chats.sessions import mission_goals
from agent_runtime.install_roots import ensure_install_identity
from agent_runtime.install_roots import roots
from agent_runtime.serve import RpcContext, serve_rpc
from tests.agent_runtime.chat_seed import agent_with_profile, chat_store, stored_chat
from tests.agent_runtime.test_identity_edits import INSTANCE, PREVIEW, reason, result, target
from tests.agent_runtime.test_instance_history import OWNER, OTHER, _write_sql, create
from tests.agent_runtime.placed_agent import PERSONA, WORKSPACE, placed_agent, qa_persona  # noqa: F401  (fixtures)
from tests.agent_runtime.recorded_owner import recorded_owner  # noqa: F401  (fixture)

METHOD = "runtime.mission.list"


def rpc(method=METHOD, context=None, **params):
    if method == METHOD:
        params.setdefault("install_id", ensure_install_identity(roots.store_root()).install_id)
    return serve_rpc.handle_request({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, context)


def read(**params):
    return result(rpc(client_scope=OWNER, **params))


def arm(agent, label="Ship", owner=OWNER):
    sid = create(agent, label, owner)
    chat_goal.manager(sid).set(label)
    return sid


def edit(agent, sid, scope=OWNER, **extra):
    return rpc(INSTANCE, persona_instance_id=agent["persona_instance_id"], goal_id=sid, client_scope=scope, **extra)


def test_identity_requires_real_goal(placed_agent):
    ensure_install_identity(roots.store_root())
    sid = create(placed_agent, "empty")
    assert reason(edit(placed_agent, sid)) == "goal_not_found"
    assert reason(edit(placed_agent, "arbitrary")) == "goal_not_found"
    goal = chat_goal.manager(sid)
    goal.set("A real goal")
    assert reason(edit(placed_agent, sid, OTHER)) == "goal_not_found"
    result(edit(placed_agent, sid))
    assert reason(edit(placed_agent, "", OTHER)) == "goal_not_found"
    assert read()["items"][0]["agent_count"] == 1
    result(edit(placed_agent, ""))
    assert read()["items"][0]["agent_count"] == 0
    goal.clear()
    assert reason(edit(placed_agent, sid)) == "goal_not_found"
    assert not read()["items"]


def test_scoped_root_navigation(placed_agent):
    sid = arm(placed_agent)
    chat_goal.manager(sid).mark_done("ok")
    response = read(workspace_id=WORKSPACE)
    item, = response["items"]
    assert item["mission_id"] == sid and item["title"] == "Ship" and item["agent_count"] == 0
    assert item["target"] == {"persona_id": PERSONA, "persona_instance_id": placed_agent["persona_instance_id"],
                              "install_id": response["scope"]["install_id"], "workspace_id": WORKSPACE, "session_id": sid}
    assert item["next_action"] == "open_console"
    exact = dict(mode="exact", mission_id=sid, workspace_id=WORKSPACE, expected_item_revision=item["item_revision"])
    assert read(**exact)["items"] == [item]
    assert reason(rpc(**{**exact, "workspace_id": "elsewhere"})) == "mission_not_found"
    assert reason(rpc(install_id="elsewhere")) == "installation_changed"
    chat_goal.manager(sid).set("Again")
    assert reason(rpc(client_scope=OWNER, **exact)) == "stale_item"


def test_suppress_foreign_and_share_untagged(placed_agent):
    secret = arm(placed_agent, "Classified", OTHER)
    visible = {arm(placed_agent), arm(placed_agent, "Shared", None)}
    answer = read()
    assert {i["mission_id"] for i in answer["items"]} == visible
    assert answer["summary"]["mission_count"] == 2
    assert not any(key in json.dumps(answer) for key in ("Classified", secret, OTHER, "details_hidden"))
    exact = dict(mode="exact", client_scope=OWNER, workspace_id=WORKSPACE)
    assert rpc(mission_id=secret, **exact) == rpc(mission_id="missing", **exact)
    assert len(result(rpc())["items"]) == 3


@pytest.mark.parametrize("failure", [ValueError("invalid session journal"), PermissionError()])
def test_read_failure_never_returns_empty(placed_agent, monkeypatch, failure):
    """A turn journal that cannot be read (torn file, denied directory) cannot certify no question waits."""
    from agent_runtime.chat_turn.engine.mission_chat_turns import reads

    arm(placed_agent)

    def unreadable(*, strict=False):
        raise failure

    monkeypatch.setattr(reads, "newest_turn_record_per_chat", unreadable)
    response = rpc(client_scope=OWNER)
    assert "result" not in response
    assert response["error"]["data"] == {"reason": "mission_unavailable", "complete": False, "fresh": False}


def test_a_session_owner_that_does_not_answer_is_no_empty_list(placed_agent, recorded_owner):  # noqa: F811
    """What waits and what runs is the owner's to say: silent, the list says it does not know, and answers again after."""
    sid = arm(placed_agent)
    assert [item["mission_id"] for item in read()["items"]] == [sid]
    recorded_owner.answers = False
    # MUTATION: read on in ``_mission_collect`` and in ``_owner_tickets`` and a question that waits is not in the list.
    assert rpc(client_scope=OWNER)["error"]["data"] == {"reason": "mission_unavailable", "complete": False, "fresh": False}
    recorded_owner.answers = True
    assert [item["mission_id"] for item in read()["items"]] == [sid]


def test_live_goal_loop_and_running_work(placed_agent):
    sid = arm(placed_agent)
    goal = chat_goal.manager(sid)

    def phase():
        return read()["items"][0]["phase"]

    assert phase() == "unknown"
    goal.state.last_verdict = "blocked"
    goal.pause("judge")
    assert phase() == "blocked"
    goal.resume()
    assert phase() == "unknown"
    result(edit(placed_agent, sid))
    assert phase() == "unknown"
    goal.mark_done("success")
    assert phase() == "ready"


def test_running_attempt_failure_death_and_stop(placed_agent):
    from agent_runtime.chat_turn import persist_mission_chat_turn
    from agent_runtime.chats import persona_chat_root_lease

    sid = arm(placed_agent)

    def transition(turn, state, expected, **facts):
        persist_mission_chat_turn(session_id=sid, turn_id=turn, client_message_id=turn,
                                  state=state, elements=[], write_ahead=True,
                                  metadata={"root_chat_session_id": sid, **facts})
        item, = read()["items"]
        assert item["phase"] == expected
        return item

    with persona_chat_root_lease(sid):  # as a running turn holds it
        transition("t1", "executing", "in_progress")
        transition("t1", "provider_refused", "failed")
        transition("t2", "executing", "in_progress")
    # The same record with no turn holding the chat: its process died, and a person is asked to look.
    item, = read()["items"]
    assert (item["phase"], item["needs_attention"], item["next_action"]) == ("failed", True, "open_console")
    transition("t3", "interrupted", "failed")  # a run that raised with no reply
    transition("t4", "interrupted", "unknown", stopped=True)  # the person's own Stop is no failure
    chat_goal.manager(sid).mark_done("done")
    assert read()["items"][0]["phase"] == "ready"


def test_a_turn_that_died_with_the_session_owner_reads_failed(placed_agent):
    """Upstream's own store, through what an owner does at a restart: a new epoch, then its boot recovery."""
    from agent_runtime.chats.sessions.chat_record import open_chat_writer
    from gateway.session_unattended_unknown import settle_recovered_unattended

    sid = arm(placed_agent)

    def phase():
        return read()["items"][0]["phase"]

    def die(db, principal, request_id):
        epoch = db.runtime.begin_epoch(instance_id=request_id)
        db.admissions.admit(epoch=epoch, principal_id=principal, session_id=sid, request_id=request_id,
                            payload={"text": "go on"})
        db.admissions.claim(epoch=epoch, session_id=sid)
        restarted = db.runtime.begin_epoch(instance_id=request_id + "-again")
        db.admissions.recover(epoch=restarted)
        settle_recovered_unattended(db, restarted)
        return restarted

    with open_chat_writer(sid) as db:
        epoch = die(db, "human", "asked")
        assert phase() == "failed"
        [lost] = db.admissions.list_unknown()
        db.admissions.resolve_unknown(epoch=epoch, admission_id=lost.admission_id, generation=lost.generation)
        assert phase() == "unknown"  # the person discarded it
        # The goal's own follow-up has nobody to ask: the owner closes it at the restart.
        die(db, "automation:goal", "followed-up")
        assert not db.admissions.list_unknown() and phase() == "failed"


def test_a_turn_that_failed_on_a_living_session_owner_reads_failed(placed_agent):
    from agent_runtime.chats.sessions.chat_record import open_chat_writer
    from persistence.conversation.messages import NewMessage

    sid = arm(placed_agent)

    def take(db, epoch, request_id, outcome):
        db.admissions.admit(epoch=epoch, principal_id="human", session_id=sid, request_id=request_id,
                            payload={"text": "go on"})
        turn = db.admissions.claim(epoch=epoch, session_id=sid)
        db.messages.append(sid, NewMessage(role="user", content="go on"))
        db.admissions.settle(epoch=epoch, admission_id=turn.admission_id, generation=turn.generation, outcome=outcome,
                             result={"result": {"final_response": ""}, "usage": {}})
        [item] = read()["items"]
        return item["phase"], item["needs_attention"], item["next_action"]

    with open_chat_writer(sid) as db:
        epoch = db.runtime.begin_epoch(instance_id="owner")
        assert take(db, epoch, "one", "failed") == ("failed", True, "open_console")
        assert take(db, epoch, "two", "completed")[0] == "unknown"  # the next turn is newer than the failure
        assert take(db, epoch, "three", "interrupted")[0] == "unknown"  # the person's own Stop is no failure
        take(db, epoch, "four", "failed")
    chat_goal.manager(sid).set("Another goal")
    assert read()["items"][0]["phase"] == "unknown"  # the failure is older than this goal


def test_attention_order_and_cursor_bind_the_whole_visible_answer(placed_agent):
    blocked = arm(placed_agent, "First")
    goal = chat_goal.manager(blocked)
    goal.state.last_verdict = "blocked"
    goal.pause("blocked")
    second = arm(placed_agent, "Second")
    chat_goal.manager(second).mark_done("done")
    page = read(limit=1)
    assert not page["complete"] and page["fresh"]
    assert page["items"][0]["mission_id"] == blocked
    assert page["summary"]["pulse"] == "attention"
    assert read(mode="attention")["items"] == page["items"]
    cursor = page["next_cursor"]
    final = read(limit=1, cursor=cursor)
    assert final["complete"] and final["items"][0]["mission_id"] == second
    assert reason(rpc(limit=1, client_scope=OTHER, cursor=cursor)) == "stale_cursor"
    goal.resume()
    assert reason(rpc(limit=1, client_scope=OWNER, cursor=cursor)) == "stale_cursor"


def test_older_answer_finishing_last_has_lower_revision(placed_agent, monkeypatch):
    sid = arm(placed_agent)
    slow, release = threading.Event(), threading.Event()
    original = mission_list._mission_page

    def delay(*args):
        page = original(*args)
        if not slow.is_set():
            slow.set()
            assert release.wait(15)
        return page

    monkeypatch.setattr(mission_list, "_mission_page", delay)
    with ThreadPoolExecutor(max_workers=4) as pool:
        first = pool.submit(read)
        try:
            assert slow.wait(15)
            chat_goal.manager(sid).mark_done("verified")
            newer = list(pool.map(lambda _: read(), range(6)))
        finally:
            release.set()
        older = first.result()
    assert older["items"][0]["phase"] == "unknown"
    assert all(r["items"][0]["phase"] == "ready" for r in newer)
    revisions = {r["revision"] for r in newer}
    assert len(revisions) == 6 and min(revisions) > older["revision"]


def test_only_current_readers_hear_goal_membership_and_phase_changes(placed_agent):
    from tests.agent_runtime.peer_calls._bound_computer import caller_context
    from tests.agent_runtime.test_instance_history import _computer

    subscribe = "runtime.lists.subscribe"
    own, foreign, computer = [], [], []
    heard = threading.Event()

    def watcher(key, inbox):
        def emit(frame):
            if frame["params"].get("kind") == "missions":
                inbox.append(frame["params"])
                if inbox is own:
                    heard.set()
        return RpcContext(connection_key=key, emit=emit)

    mine, theirs = watcher("mine", own), watcher("foreign", foreign)
    paired = caller_context(_computer("account"), emit=watcher("phone", computer).emit, connection_key="phone")
    live = [True]
    proof = paired.computer_binding

    class Binding:
        scope_for = proof.scope_for

        def current(self):
            return live[0] and proof.current()

    paired = replace(paired, computer_binding=Binding())
    install = ensure_install_identity(roots.store_root()).install_id
    try:
        for context, scope in ((theirs, OTHER), (paired, OWNER), (mine, OWNER)):
            result(rpc(subscribe, context, client_scope=scope))
        sid = arm(placed_agent)
        assert heard.wait(10) and computer
        live[0] = False
        for change in (lambda: result(edit(placed_agent, sid)),
                       lambda: chat_goal.manager(sid).mark_done("ok"),
                       lambda: chat_goal.manager(sid).clear()):
            heard.clear()
            change()
            assert heard.wait(10)
        assert len(own) == 4 and len(computer) == 1 and not foreign
        assert own == [{"kind": "missions", "install_id": install, "workspace_id": WORKSPACE}] * 4
    finally:
        live[0] = True
        for context in (mine, theirs, paired):
            rpc(subscribe, context, watch=False)
        from agent_runtime.serve.socket import list_changes

        if (follower := list_changes._follower) is not None:
            follower.join(3)





def test_preview_rechecks_goal_at_apply_and_never_discloses_foreign_link(placed_agent):
    sid = arm(placed_agent)
    seat = PersonaInstanceStore().get(placed_agent["persona_instance_id"])
    subject = target(PERSONA, seat)
    loaded = result(rpc(PREVIEW, subject=subject, client_scope=OWNER))
    body = {"persona_instance_id": seat.id, "goal_id": sid}
    preview = result(rpc(PREVIEW, subject=subject, client_scope=OWNER,
                         expected_profile_revision=loaded["profile"]["revision"],
                         intent={"method": INSTANCE, "params": body}))
    review = {"token": preview["review_token"], "request_id": "membership", "choice": "as_asked"}
    chat_goal.manager(sid).clear()
    assert reason(edit(placed_agent, sid, review=review)) == "goal_not_found"
    assert not PersonaInstanceStore().get(seat.id).goal_id
    chat_goal.manager(sid).set("Private")
    result(edit(placed_agent, sid))
    for scope in (OWNER, OTHER):
        directory = result(rpc("runtime.agent.directory", client_scope=scope))
        profile = result(rpc(PREVIEW, subject=subject, client_scope=scope))["profile"]
        assert (sid in json.dumps(directory)) == (scope == OWNER)
        assert (sid in json.dumps(profile)) == (scope == OWNER)


def test_torn_goal_and_unreadable_chat_head_are_not_absence(placed_agent, monkeypatch):
    sid = arm(placed_agent)
    with closing(chat_store()) as db:
        _write_sql(db, "UPDATE state_meta SET value=? WHERE key=?", ("broken", "goal:" + sid))
    assert reason(rpc(client_scope=OWNER)) == "mission_unavailable"
    assert not result(rpc(client_scope=OTHER))["items"]
    with closing(chat_store()) as db:
        _write_sql(db, "DELETE FROM state_meta WHERE key=?", ("goal:" + sid,))
    from contextlib import nullcontext

    from agent_runtime.chats.sessions import chat_record
    monkeypatch.setattr(chat_record.chat_session_db, "chat_session_db_read_scope", lambda _scope: nullcontext(None))
    assert reason(rpc(client_scope=OWNER)) == "mission_unavailable"


def test_computer_scope_cannot_be_widened_or_reused_after_revocation(placed_agent):
    from tests.agent_runtime.peer_calls._bound_computer import caller_context
    from tests.agent_runtime.test_instance_history import _computer

    arm(placed_agent, "other", OTHER)
    sid = arm(placed_agent, "mine", OWNER)
    queued = []
    context = caller_context(_computer("account"))
    assert [item["mission_id"] for item in result(rpc(context=context))["items"]] == [sid]
    assert "error" in rpc(context=context, client_scope=OTHER)
    proof = context.computer_binding

    class Expiring:
        scope_for = proof.scope_for
        live = True

        def current(self):
            return self.live

    grant = Expiring()
    context = replace(context, computer_binding=grant, spawn_reply=lambda task: queued.append(task) or True)
    rpc(context=context)
    grant.live = False
    assert reason(queued[0]()) == "device_account_unbound"


def test_two_heads_same_title_distinct_roots_one_shared_membership(isolate_agent_runtime_root):
    from tests.agent_runtime.office_seed import seed_workspace_record

    seed_workspace_record("ws1")
    agents, chats = [], []
    for name in ("alice", "bob"):  # each agent's chat is in its own profile's store
        home, agent = agent_with_profile(name)
        agents.append(agent)
        with closing(chat_store(home)) as db:
            chats.append(stored_chat(db, f"persona_chat_{agent.id}_0123456789ab", name))
    alices, bobs = chats
    for agent in agents:
        PersonaInstanceStore().update(replace(agent, goal_id=alices))
    for chat in chats:
        goal = chat_goal.manager(chat)
        goal.set("The same title")
        goal.mark_done("done")
    items = {item["mission_id"]: item for item in read()["items"]}
    assert set(items) == {alices, bobs}
    assert (items[bobs]["agent_count"], items[alices]["agent_count"]) == (0, 2)
    assert items[alices]["target"]["persona_instance_id"] == agents[0].id
    assert items[alices]["target"]["session_id"] == alices


def test_bad_journal_refuses_a_complete_answer(placed_agent):
    from agent_runtime.chat_turn.engine.mission_chat_turns.storage import _session_file_path

    sid = arm(placed_agent)
    for source in (_session_file_path(sid),):
        source.parent.mkdir(exist_ok=True, parents=True)
        source.write_text("{", encoding="utf8")
        assert reason(rpc(client_scope=OWNER)) == "mission_unavailable"
        source.unlink()


@pytest.mark.parametrize("params", [{"all_accounts": True}, {"mode": "exact"}, {"limit": True},
                                    {"mission_id": "x"}, {"limit": 0}, {"cursor": ""}, {"workspace_id": None}])
def test_closed_query_shape(isolate_agent_runtime_root, params):
    assert rpc(**params)["error"]["code"] == -32602


def test_live_socket_round_trip(placed_agent):
    from tests.agent_runtime.test_serve_rpc_office import _read_rpc
    from tests.agent_runtime.test_serve_socket_lane import client, running_serve

    install = ensure_install_identity(roots.store_root()).install_id
    root = arm(placed_agent)
    secret = arm(placed_agent, "Hidden", OTHER)
    with running_serve() as handle, client(handle, name="missions") as (connection, _):
        connection.send({"jsonrpc": "2.0", "id": "deck", "method": METHOD,
                         "params": {"install_id": install, "client_scope": OWNER}})
        response = result(_read_rpc(connection, "deck"))
        assert response["complete"] and response["fresh"]
        assert [row["mission_id"] for row in response["items"]] == [root]
        assert secret not in json.dumps(response)


def test_mission_follows_only_a_ledger_proven_chat_move(placed_agent):
    """A chat an older Hermes moved to another of its agent's instances: the move's ledger says so, its row alone does not."""
    from agent_runtime.agents.locations import persona_chat_moves_path

    store = PersonaInstanceStore()
    first = store.get(placed_agent["persona_instance_id"])
    second = replace(first, id=first.id + "_b", default_chat_session_id=None)
    store.write(second)
    with closing(chat_store()) as db:
        sid = stored_chat(db, f"persona_chat_{first.id}_0123456789ab", PERSONA)
    goal = chat_goal.manager(sid)
    goal.set("Follow the saved root")
    goal.mark_done("done")
    original, = read()["items"]
    assert original["target"]["persona_instance_id"] == first.id
    with closing(chat_store()) as db:
        _write_sql(db, "UPDATE sessions SET model_config=json_set(model_config, '$.persona_instance_id', ?) WHERE id=?",
                   (second.id, sid))
    assert reason(rpc(client_scope=OWNER)) == "mission_unavailable"
    persona_chat_moves_path().parent.mkdir(parents=True, exist_ok=True)
    persona_chat_moves_path().write_text(json.dumps({sid: second.id}), encoding="utf-8")
    moved, = read()["items"]
    assert moved["mission_id"] == original["mission_id"] == sid
    assert moved["target"]["persona_instance_id"] == second.id
    assert moved["item_revision"] != original["item_revision"]
